import json
from pathlib import Path
import shutil
import chromadb
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import BASE_DIR, CHROMA_DIR, DATA_DIR
from app.ingest import ingest_pdf
from app.chain import answer_question, stream_answer

# Create the FastAPI application instance
app = FastAPI(title="AskDoc")

# Serve CSS and JavaScript files from AskDoc/static at the /static URL path
STATIC_DIR = BASE_DIR / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class QuestionRequest(BaseModel):
    """Expected JSON body for POST /ask."""

    question: str


def save_uploaded_pdf(uploaded_file: UploadFile):
    """Validate an uploaded PDF file and save it inside the data/ folder."""
    if not uploaded_file.filename:
        raise HTTPException(status_code=400, detail="No file was uploaded.")

    # Use only the file name (not any folder path) for safety
    safe_name = Path(uploaded_file.filename).name
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    destination_path = DATA_DIR / safe_name

    # Copy uploaded file bytes to disk
    with open(destination_path, "wb") as destination_file:
        shutil.copyfileobj(uploaded_file.file, destination_file)

    return destination_path


@app.get("/")
def read_root():
    """Serve the chat web page when the user visits the root URL."""
    return FileResponse(STATIC_DIR / "index.html")


def remove_old_pdfs(keep_path=None):
    """Delete PDFs from data/ (all of them if keep_path is None, or all except keep_path)."""
    if not DATA_DIR.exists():
        return

    for existing_file in DATA_DIR.glob("*.pdf"):
        if keep_path is None or existing_file != keep_path:
            existing_file.unlink()


@app.get("/document")
def get_active_document():
    """Return the currently indexed PDF name and chunk count, if any."""
    if not Path(CHROMA_DIR).exists():
        return {"file_name": None, "chunks_count": 0}

    client = chromadb.PersistentClient(path=CHROMA_DIR)
    collections = client.list_collections()
    if not collections:
        return {"file_name": None, "chunks_count": 0}

    collection = collections[0]
    count = collection.count()
    if count == 0:
        return {"file_name": None, "chunks_count": 0}

    # Read the file_name metadata from the first stored chunk
    sample = collection.get(limit=1, include=["metadatas"])
    metadatas = sample.get("metadatas") or []
    file_name = metadatas[0].get("file_name") if metadatas else None
    return {"file_name": file_name, "chunks_count": count}


@app.delete("/document")
def clear_active_document():
    """Delete all indexed chunks from Chroma and remove stored PDFs from data/."""
    if Path(CHROMA_DIR).exists():
        client = chromadb.PersistentClient(path=CHROMA_DIR)
        for col in client.list_collections():
            client.delete_collection(col.name)

    remove_old_pdfs(keep_path=None)
    return {"message": "Cleared active PDF and vector database."}


@app.post("/upload")
def upload_pdf(file: UploadFile = File(...)):
    """Upload a PDF, save it to data/, and index only its chunks into Chroma."""
    saved_path = save_uploaded_pdf(file)

    try:
        chunks = ingest_pdf(str(saved_path))
    except ValueError as error:
        # Remove the invalid uploaded file if ingestion failed
        if saved_path.exists():
            saved_path.unlink()
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Failed to process PDF: {error}")

    # Remove older PDFs only after the new PDF succeeds
    remove_old_pdfs(saved_path)

    return {
        "message": "PDF uploaded and indexed successfully.",
        "file_name": saved_path.name,
        "chunks_created": len(chunks),
    }


@app.post("/ask")
def ask_question(request: QuestionRequest):
    """Answer a question using the indexed PDF chunks and return citations."""
    clean_question = request.question.strip()
    if not clean_question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        result = answer_question(clean_question)
    except FileNotFoundError as error:
        # Return 400 if the user tries to ask before any PDF is uploaded
        raise HTTPException(status_code=400, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Failed to answer question: {error}")

    return result


def format_sse_event(payload):
    """Convert a Python dictionary into a Server-Sent Events (SSE) message string."""
    return f"data: {json.dumps(payload)}\n\n"


@app.post("/ask/stream")
def ask_question_stream(request: QuestionRequest):
    """Stream the answer token-by-token using Server-Sent Events (SSE)."""
    clean_question = request.question.strip()
    if not clean_question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    def event_generator():
        try:
            for event in stream_answer(clean_question):
                yield format_sse_event(event)
        except (FileNotFoundError, ValueError) as error:
            yield format_sse_event({"type": "error", "detail": str(error)})
        except Exception as error:
            yield format_sse_event(
                {"type": "error", "detail": f"Failed to answer question: {error}"}
            )

    # Return a streaming HTTP response with SSE media type and no caching
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )

from pathlib import Path
import shutil
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import BASE_DIR, DATA_DIR
from app.ingest import ingest_pdf
from app.chain import answer_question

# Create the FastAPI application instance
app = FastAPI(title="Document Q&A Chatbot")

# Serve CSS and JavaScript files from doc-qa/static at the /static URL path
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


@app.post("/upload")
def upload_pdf(file: UploadFile = File(...)):
    """Upload a PDF, save it to data/, and index its chunks into Chroma."""
    saved_path = save_uploaded_pdf(file)

    try:
        chunks = ingest_pdf(str(saved_path))
    except ValueError as error:
        # Return 400 for user-fixable issues like scanned/empty PDFs or missing API key
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Failed to process PDF: {error}")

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

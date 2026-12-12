from pathlib import Path
import sys
import time
from pypdf import PdfReader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma

from app.config import (
    CHROMA_DIR,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    EMBEDDING_MODEL_NAME,
)

# Store the embedding model once in memory so we do not reload it on every request
_embedding_model = None


def load_pdf(pdf_path):
    """Read a PDF file and return one LangChain Document per non-empty page."""
    file_path = Path(pdf_path)

    # Stop early with a clear message if the file does not exist
    if not file_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    # Extract text from each page using pypdf and attach citation metadata
    reader = PdfReader(str(file_path))
    pages = []
    for page_index, page in enumerate(reader.pages):
        page_text = page.extract_text() or ""
        if page_text.strip():
            doc = Document(
                page_content=page_text,
                metadata={
                    "file_name": file_path.name,
                    "page_number": page_index + 1,
                },
            )
            pages.append(doc)

    if not pages:
        raise ValueError(
            f"No text was found in {pdf_path}. Scanned image PDFs are not supported."
        )

    return pages


def split_pages_into_chunks(pages):
    """Split page documents into smaller overlapping chunks for embedding."""
    # RecursiveCharacterTextSplitter tries paragraphs first, then sentences, then words
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(pages)
    return chunks


def get_embedding_model():
    """Create the local Hugging Face embedding model once and reuse it."""
    global _embedding_model

    # Load the model only the first time; reuse the same object after that
    if _embedding_model is None:
        _embedding_model = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL_NAME)

    return _embedding_model


def save_chunks_to_chroma(chunks):
    """Clear any previous PDF vectors and store only the new chunks in Chroma."""
    embeddings = get_embedding_model()

    # Open the existing Chroma store and clear old vectors without deleting the SQLite file
    vector_store = Chroma(
        persist_directory=CHROMA_DIR,
        embedding_function=embeddings,
    )
    vector_store.reset_collection()

    # Embed and store only the new PDF's chunks
    vector_store.add_documents(chunks)


def ingest_pdf(pdf_path):
    """Run the full PDF ingestion pipeline: load, split, embed, and store."""
    ingest_start = time.time()

    print(f"Loading PDF: {pdf_path}")
    pages = load_pdf(pdf_path)
    print(f"Loaded {len(pages)} page(s) with text.")

    chunks = split_pages_into_chunks(pages)
    print(f"Split into {len(chunks)} chunk(s).")

    print("Creating local embeddings and saving to Chroma...")
    save_chunks_to_chroma(chunks)
    total_time = time.time() - ingest_start
    print(f"Done! Saved {len(chunks)} chunk(s) to {CHROMA_DIR}")
    print(f"Ingestion total time: {total_time:.2f}s")

    return chunks


# Allow testing this file directly from the terminal
if __name__ == "__main__":
    # Expect one command-line argument: the path to a PDF file
    if len(sys.argv) < 2:
        print("Usage: python -m app.ingest <path-to-pdf>")
        sys.exit(1)

    pdf_file_path = sys.argv[1]
    stored_chunks = ingest_pdf(pdf_file_path)

    # Print a quick preview of the first chunk to confirm metadata looks right
    first_chunk = stored_chunks[0]
    print("\n--- First Chunk Preview ---")
    print(f"File: {first_chunk.metadata['file_name']}")
    print(f"Page: {first_chunk.metadata['page_number']}")
    print(f"Text: {first_chunk.page_content[:200]}...")

from pathlib import Path
import os
from dotenv import load_dotenv

# Build the path to the project root folder (doc-qa/)
BASE_DIR = Path(__file__).resolve().parent.parent

# Load secret keys and environment variables from doc-qa/.env
load_dotenv(BASE_DIR / ".env")

# Folder paths for uploaded PDFs and the local Chroma vector database
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = str(BASE_DIR / "chroma_db_bge")

# Read the Gemini API key from the environment
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")

# Settings for splitting PDF text into chunks (in characters)
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200

# Local Hugging Face model used to turn text chunks into numerical vectors (embeddings)
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"

# Gemini chat model used to generate answers from retrieved chunks
LLM_MODEL = "gemini-3.5-flash-lite"

# Number of top matching chunks to retrieve for each question
TOP_K_CHUNKS = 4


def check_api_key():
    """Make sure a real Gemini API key is set before calling the API."""
    if not GOOGLE_API_KEY or GOOGLE_API_KEY == "your_gemini_api_key_here":
        raise ValueError(
            "Missing GOOGLE_API_KEY. Open doc-qa/.env and paste your real Gemini API key."
        )

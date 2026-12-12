from pathlib import Path
import time
from langchain_chroma import Chroma

from app.config import CHROMA_DIR, TOP_K_CHUNKS
from app.ingest import get_embedding_model


def get_vector_store():
    """Load the saved Chroma vector database from disk."""
    # Stop with a clear message if no PDF has been ingested yet
    if not Path(CHROMA_DIR).exists():
        raise FileNotFoundError(
            f"Vector database not found at {CHROMA_DIR}. Run ingestion first."
        )

    # Reuse the shared local Hugging Face embedding model
    embeddings = get_embedding_model()
    return Chroma(
        persist_directory=CHROMA_DIR,
        embedding_function=embeddings,
    )


def retrieve_relevant_chunks(question, top_k=TOP_K_CHUNKS):
    """Search Chroma and return the top matching document chunks for a question."""
    retrieval_start = time.time()
    vector_store = get_vector_store()

    # Convert the question into an embedding and find the closest stored chunks
    chunks = vector_store.similarity_search(question, k=top_k)
    print(f"Retrieval time: {time.time() - retrieval_start:.2f}s")
    return chunks

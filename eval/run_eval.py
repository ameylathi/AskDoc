import json
from pathlib import Path
import time
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma

from app.config import BASE_DIR, DATA_DIR, TOP_K_CHUNKS
from app.ingest import get_embedding_model, load_pdf
from app.chain import build_prompt, format_chunks_for_prompt, get_llm

# Chunk sizes (in characters) to compare during evaluation
CHUNK_SIZES_TO_TEST = [300, 600, 1000]
TEST_SET_PATH = BASE_DIR / "eval" / "test_set.json"


def load_test_set(test_set_path):
    """Read the evaluation questions and expected answers from JSON."""
    with open(test_set_path, "r", encoding="utf-8") as file:
        return json.load(file)


def build_eval_vector_store(pages, chunk_size, chunk_overlap, embeddings):
    """Split pages for one chunk size and store them in an in-memory Chroma collection."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    chunks = splitter.split_documents(pages)

    # Keep evaluation in memory so we do not overwrite the main chroma_db/ folder
    vector_store = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        collection_name=f"eval_chunk_{chunk_size}",
    )
    return vector_store, len(chunks)


def check_answer_keywords(answer_text, expected_keywords):
    """Return True if every expected keyword appears in the answer (case-insensitive)."""
    lowered_answer = answer_text.lower()
    for keyword in expected_keywords:
        if keyword.lower() not in lowered_answer:
            return False
    return True


def evaluate_chunk_size(pages, questions, chunk_size, embeddings, llm):
    """Measure retrieval page accuracy and answer accuracy for one chunk size."""
    chunk_overlap = chunk_size // 5
    start_time = time.time()

    print(f"\n=== Testing chunk_size={chunk_size}, chunk_overlap={chunk_overlap} ===")
    vector_store, num_chunks = build_eval_vector_store(
        pages, chunk_size, chunk_overlap, embeddings
    )
    print(f"Created {num_chunks} chunks.")

    page_hits = 0
    answer_hits = 0

    try:
        for index, item in enumerate(questions, start=1):
            question = item["question"]
            expected_page = item["expected_page"]
            expected_keywords = item["expected_keywords"]

            # 1. Measure retrieval: did Chroma return at least one chunk from the right page?
            retrieved_chunks = vector_store.similarity_search(question, k=TOP_K_CHUNKS)
            retrieved_pages = [
                chunk.metadata.get("page_number") for chunk in retrieved_chunks
            ]
            is_page_hit = expected_page in retrieved_pages
            if is_page_hit:
                page_hits += 1

            # 2. Measure generation: did Gemini include the expected answer keywords?
            context = format_chunks_for_prompt(retrieved_chunks)
            prompt = build_prompt(question, context)
            response = llm.invoke(prompt)
            answer_text = str(response.text).strip()

            is_answer_hit = check_answer_keywords(answer_text, expected_keywords)
            if is_answer_hit:
                answer_hits += 1

            page_status = "PASS" if is_page_hit else "FAIL"
            answer_status = "PASS" if is_answer_hit else "FAIL"
            print(
                f"  Q{index}: page={page_status} (got {retrieved_pages}, expected {expected_page}) "
                f"| answer={answer_status}"
            )
    finally:
        # Clean up the temporary in-memory collection
        vector_store.delete_collection()

    elapsed_seconds = round(time.time() - start_time, 1)
    return {
        "chunk_size": chunk_size,
        "num_chunks": num_chunks,
        "page_hits": page_hits,
        "answer_hits": answer_hits,
        "total": len(questions),
        "elapsed_seconds": elapsed_seconds,
    }


def print_comparison_table(results):
    """Print a side-by-side summary table comparing all tested chunk sizes."""
    print("\n================ Evaluation Summary ================")
    print(
        f"{'Chunk Size':<12} {'Chunks':<8} {'Page Accuracy':<16} {'Answer Accuracy':<17} {'Time (s)'}"
    )
    print("-" * 68)

    for row in results:
        total = row["total"]
        page_pct = (row["page_hits"] / total) * 100
        answer_pct = (row["answer_hits"] / total) * 100
        page_str = f"{row['page_hits']}/{total} ({page_pct:.0f}%)"
        answer_str = f"{row['answer_hits']}/{total} ({answer_pct:.0f}%)"
        print(
            f"{row['chunk_size']:<12} {row['num_chunks']:<8} "
            f"{page_str:<16} {answer_str:<17} {row['elapsed_seconds']}"
        )


def main():
    """Load the test set and PDF, then evaluate every chunk size."""
    test_data = load_test_set(TEST_SET_PATH)
    pdf_path = Path(DATA_DIR) / test_data["pdf_file"]
    questions = test_data["questions"]

    pages = load_pdf(str(pdf_path))
    embeddings = get_embedding_model()
    llm = get_llm()

    results = []
    for chunk_size in CHUNK_SIZES_TO_TEST:
        summary = evaluate_chunk_size(pages, questions, chunk_size, embeddings, llm)
        results.append(summary)

    print_comparison_table(results)


if __name__ == "__main__":
    main()

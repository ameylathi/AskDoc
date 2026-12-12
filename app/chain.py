import sys
import time
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import LLM_MODEL, check_api_key
from app.retriever import retrieve_relevant_chunks

# Store the Gemini LLM client once in memory so we reuse it across questions
_llm = None


def format_chunks_for_prompt(chunks):
    """Combine retrieved chunks into numbered text blocks without source labels."""
    formatted_parts = []
    for index, chunk in enumerate(chunks, start=1):
        # Keep chunk text clean so the LLM does not repeat file names or page numbers
        block = f"[Chunk {index}]\n{chunk.page_content}"
        formatted_parts.append(block)

    return "\n\n".join(formatted_parts)


def build_prompt(question, context):
    """Build a prompt for short markdown answers without inline citations."""
    # Tell Gemini to give a 1-line answer first, bullet points after, and no citations
    return (
        "You are a helpful assistant answering questions about uploaded documents.\n"
        "Use ONLY the context below to answer the question.\n"
        "Format your answer in short markdown:\n"
        "- Start with a clear one-line answer first.\n"
        "- Follow with short bullet points for supporting details if helpful.\n"
        "Do NOT write citations, file names, or page numbers in your answer.\n"
        'If the answer is not in the context, say: "I could not find this in the document"\n\n'
        f"Context:\n{context}\n\n"
        f"Question: {question}\n\n"
        "Answer:"
    )


def get_llm():
    """Create the Gemini chat model once and reuse it across questions."""
    global _llm

    if _llm is None:
        # Make sure GOOGLE_API_KEY is configured before calling Gemini
        check_api_key()

        # Keep retries low, set a 30s timeout, and minimize thinking for fast answers
        _llm = ChatGoogleGenerativeAI(
            model=LLM_MODEL,
            temperature=0.2,
            max_retries=1,
            timeout=30,
            thinking_level="minimal",
        )

    return _llm


def extract_sources(chunks):
    """Build a deduplicated list of file names and page numbers from chunk metadata."""
    sources = []
    seen = set()

    for chunk in chunks:
        file_name = chunk.metadata.get("file_name", "Unknown file")
        page_number = chunk.metadata.get("page_number", "?")
        key = (file_name, page_number)

        # Keep each unique (file_name, page_number) pair once, in relevance order
        if key not in seen:
            seen.add(key)
            sources.append({"file_name": file_name, "page_number": page_number})

    return sources


def prepare_prompt_and_sources(question):
    """Retrieve matching chunks and build the grounded prompt and sources list."""
    chunks = retrieve_relevant_chunks(question)
    if not chunks:
        return None, []

    context = format_chunks_for_prompt(chunks)
    prompt = build_prompt(question, context)
    sources = extract_sources(chunks)
    return prompt, sources


def answer_question(question):
    """Retrieve matching chunks, ask Gemini, and return the answer with sources."""
    prompt, sources = prepare_prompt_and_sources(question)
    if prompt is None:
        return {
            "answer": "I could not find this in the document",
            "sources": [],
        }

    llm = get_llm()
    llm_start = time.time()
    response = llm.invoke(prompt)
    print(f"LLM time: {time.time() - llm_start:.2f}s")

    # Use .text so we always get a plain string even if Gemini returns content blocks
    answer_text = str(response.text).strip()
    return {
        "answer": answer_text,
        "sources": sources,
    }


def stream_answer(question):
    """Stream answer tokens one by one, then yield the source list at the end."""
    prompt, sources = prepare_prompt_and_sources(question)
    if prompt is None:
        yield {
            "type": "token",
            "text": "I could not find this in the document",
        }
        yield {"type": "sources", "sources": []}
        return

    llm = get_llm()
    llm_start = time.time()

    # Stream partial chunks from Gemini as they are generated
    for chunk in llm.stream(prompt):
        token_text = str(chunk.text)
        if token_text:
            yield {"type": "token", "text": token_text}

    print(f"LLM time: {time.time() - llm_start:.2f}s")

    # Send sources once the full answer has finished streaming
    yield {"type": "sources", "sources": sources}


# Allow testing the full query pipeline directly from the terminal
if __name__ == "__main__":
    # Join all extra CLI words so users can run with or without quotes
    if len(sys.argv) < 2:
        print('Usage: python -m app.chain "Your question here"')
        sys.exit(1)

    user_question = " ".join(sys.argv[1:])
    print(f"Question: {user_question}\n")

    result = answer_question(user_question)

    print("--- Answer ---")
    print(result["answer"])
    print("\n--- Sources ---")
    for source in result["sources"]:
        print(f"- {source['file_name']} (Page {source['page_number']})")

import sys
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import LLM_MODEL, check_api_key
from app.retriever import retrieve_relevant_chunks


def format_chunks_for_prompt(chunks):
    """Combine retrieved chunks into labeled text blocks with file and page info."""
    formatted_parts = []
    for index, chunk in enumerate(chunks, start=1):
        file_name = chunk.metadata.get("file_name", "Unknown file")
        page_number = chunk.metadata.get("page_number", "?")

        # Label each chunk so the LLM knows which file and page each fact comes from
        block = (
            f"[Chunk {index} | Source: {file_name}, Page {page_number}]\n"
            f"{chunk.page_content}"
        )
        formatted_parts.append(block)

    return "\n\n".join(formatted_parts)


def build_prompt(question, context):
    """Build a grounded prompt instructing the LLM to answer using only the context."""
    # Keep instructions strict so the LLM cites pages and avoids making things up
    return (
        "You are a helpful assistant answering questions about uploaded documents.\n"
        "Use ONLY the context below to answer the question.\n"
        "Include the file name and page number in your answer when citing facts.\n"
        "If the answer is not in the context, say: "
        '"I could not find the answer in the uploaded document."\n\n'
        f"Context:\n{context}\n\n"
        f"Question: {question}\n\n"
        "Answer:"
    )


def get_llm():
    """Create and return the Gemini chat model."""
    # Make sure GOOGLE_API_KEY is configured before calling Gemini
    check_api_key()

    # Use a low temperature so answers stay factual and close to the document
    return ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=0.2)


def extract_citations(chunks):
    """Build a deduplicated list of file names and page numbers from retrieved chunks."""
    citations = []
    seen = set()

    for chunk in chunks:
        file_name = chunk.metadata.get("file_name", "Unknown file")
        page_number = chunk.metadata.get("page_number", "?")
        key = (file_name, page_number)

        # Keep each unique (file_name, page_number) pair once, in relevance order
        if key not in seen:
            seen.add(key)
            citations.append({"file_name": file_name, "page_number": page_number})

    return citations


def prepare_prompt_and_citations(question):
    """Retrieve matching chunks and build the grounded prompt and citations list."""
    chunks = retrieve_relevant_chunks(question)
    if not chunks:
        return None, []

    context = format_chunks_for_prompt(chunks)
    prompt = build_prompt(question, context)
    citations = extract_citations(chunks)
    return prompt, citations


def answer_question(question):
    """Retrieve matching chunks, ask Gemini, and return the answer with citations."""
    prompt, citations = prepare_prompt_and_citations(question)
    if prompt is None:
        return {
            "answer": "I could not find any relevant text in the uploaded document.",
            "citations": [],
        }

    llm = get_llm()
    response = llm.invoke(prompt)

    # Use .text so we always get a plain string even if Gemini returns content blocks
    answer_text = str(response.text).strip()
    return {
        "answer": answer_text,
        "citations": citations,
    }


def stream_answer(question):
    """Stream answer tokens one by one, then yield the source citations at the end."""
    prompt, citations = prepare_prompt_and_citations(question)
    if prompt is None:
        yield {
            "type": "token",
            "text": "I could not find any relevant text in the uploaded document.",
        }
        yield {"type": "citations", "citations": []}
        return

    llm = get_llm()

    # Stream partial chunks from Gemini as they are generated
    for chunk in llm.stream(prompt):
        token_text = str(chunk.text)
        if token_text:
            yield {"type": "token", "text": token_text}

    # Send citations once the full answer has finished streaming
    yield {"type": "citations", "citations": citations}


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
    for source in result["citations"]:
        print(f"- {source['file_name']} (Page {source['page_number']})")

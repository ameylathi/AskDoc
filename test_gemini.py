from pathlib import Path
import time
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import LLM_MODEL

# Load environment variables (including GOOGLE_API_KEY) from .env
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

print(f"Testing Gemini model: {LLM_MODEL}")

# Create the chat model with 0 retries and a 30s timeout so errors appear immediately
llm = ChatGoogleGenerativeAI(
    model=LLM_MODEL,
    temperature=0.2,
    max_retries=0,
    timeout=30,
)

# Send a tiny prompt and measure how long the API takes to respond
start_time = time.time()
try:
    response = llm.invoke("Say hello in one sentence.")
    elapsed = time.time() - start_time
    print(f"Answer: {str(response.text).strip()}")
    print(f"Time taken: {elapsed:.2f}s")
except Exception as error:
    elapsed = time.time() - start_time
    print(f"Failed after {elapsed:.2f}s")
    print(f"Error type: {type(error).__name__}")
    print(f"Full error: {error}")

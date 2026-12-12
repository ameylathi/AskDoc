# AskDoc — Document Q&A Chatbot (RAG)

A full-stack **Retrieval-Augmented Generation (RAG)** web app built with **FastAPI**, **LangChain**, **Chroma**, **Hugging Face local embeddings**, **Google Gemini**, and **plain HTML/CSS/JavaScript**.

Upload any text-based PDF, ask questions in natural language, and get streamed Markdown answers grounded strictly in the document — complete with **file name and page number sources**.

---

## Key Features

- **PDF Ingestion & Cleanup:** Extracts text page-by-page with `pypdf`, splits it into overlapping chunks, and automatically replaces previous document vectors in Chroma (`reset_collection`) and old PDFs in `data/`.
- **Fast Local Embeddings:** Uses Hugging Face `BAAI/bge-small-en-v1.5` (`langchain-huggingface` + `sentence-transformers`), cached once in memory for sub-second retrieval (`~0.1s` after model load).
- **Grounded Answers with Gemini:** Uses `gemini-3.5-flash-lite` with `thinking_level="minimal"` and low retries/timeout for fast, factual responses (says `"I could not find this in the document"` when the answer is not in the PDF).
- **Live Streaming (SSE):** Streams tokens in real time via `POST /ask/stream` using Server-Sent Events and renders Markdown safely with `marked.js` + `DOMPurify`.
- **Separate Source Citations:** Returns deduplicated `{file_name, page_number}` metadata from Chroma and displays them in a **Sources** section under each answer.
- **Dark / Light Mode:** Built with CSS variables, `localStorage` persistence, and `prefers-color-scheme` system theme detection.
- **Chunk-Size Evaluation:** Includes `eval/run_eval.py` to compare retrieval page accuracy and answer accuracy across chunk sizes (`300`, `600`, `1000`).

---

## Architecture

```mermaid
flowchart TD
    U["User (Browser UI)"] -->|"1. Upload PDF (POST /upload)"| API["FastAPI Backend (app/main.py)"]
    API -->|"Save active PDF"| DATA["data/ Folder"]
    API -->|"Extract & chunk text"| ING["Ingest Pipeline (app/ingest.py)"]
    ING -->|"Embed locally (BAAI/bge-small-en-v1.5)"| CHROMA["Chroma Vector DB (chroma_db_bge/)"]

    U -->|"2. Ask Question (POST /ask/stream)"| API
    API --> RET["Retriever (app/retriever.py)"]
    RET -->|"Embed query & similarity search (top 4)"| CHROMA
    CHROMA -->|"Matching chunks + page metadata"| CHAIN["RAG Chain (app/chain.py)"]
    CHAIN -->|"Grounded prompt"| GEMINI["Gemini Flash-Lite API"]
    GEMINI -->|"Streamed Markdown tokens (SSE)"| API
    API -->|"Tokens + Sources list"| U
```

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| Backend API | FastAPI, Uvicorn, Pydantic |
| RAG Orchestration | LangChain (`langchain-core`, `langchain-text-splitters`) |
| Embeddings (Local) | `langchain-huggingface`, `sentence-transformers` (`BAAI/bge-small-en-v1.5`) |
| Vector Database | Chroma (`langchain-chroma`, `chromadb`) |
| LLM | Google Gemini (`langchain-google-genai`, `gemini-3.5-flash-lite`) |
| PDF Parsing | `pypdf` |
| Frontend | Plain HTML, CSS (Variables), Vanilla JS, `marked.js`, `DOMPurify` (CDN) |

---

## Project Structure

```text
AskDoc/
├── app/
│   ├── main.py          # FastAPI routes (/, /upload, /ask, /ask/stream)
│   ├── ingest.py        # Load PDF, chunk text, create/cache BGE embeddings, save to Chroma
│   ├── retriever.py     # Load Chroma and run similarity search
│   ├── chain.py         # Build prompt, call/stream Gemini, extract source metadata
│   └── config.py        # Paths, chunk settings, model names, and API key check
├── static/
│   ├── index.html       # Chat interface + marked.js & DOMPurify CDNs
│   ├── style.css        # Light/dark theme CSS variables & message styling
│   └── script.js        # Upload handler, SSE streaming, Markdown rendering, theme toggle
├── eval/
│   ├── test_set.json    # Evaluation questions, expected keywords, and expected pages
│   └── run_eval.py      # Compares chunk sizes (300, 600, 1000) in memory
├── data/                # Active uploaded PDF
├── test_gemini.py       # Quick standalone script to test Gemini API key & latency
├── requirements.txt
├── .gitignore
└── .env                 # Local secrets (GOOGLE_API_KEY) — never commit to Git
```

---

## Local Setup & Run

### 1. Create and activate a virtual environment

```powershell
# Windows (PowerShell)
cd AskDoc
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
cd AskDoc
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure your Gemini API key

Create a `.env` file in `AskDoc/` with your key from [Google AI Studio](https://aistudio.google.com/apikey):

```env
GOOGLE_API_KEY=your_gemini_api_key_here
```

### 4. Start the web app

```bash
python -m uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000** in your browser.

> **First-run note:** The very first time you upload/ingest a PDF, `sentence-transformers` will download `BAAI/bge-small-en-v1.5` (~130 MB) from Hugging Face and cache it locally. Subsequent runs load from disk.

---

## CLI Testing & Evaluation

You can test each layer directly from the terminal inside `AskDoc/`:

```bash
# 1. Verify Gemini API connectivity and speed
python test_gemini.py

# 2. Ingest a PDF into chroma_db_bge/
python -m app.ingest "data/Amey Lathi – Resume.pdf"

# 3. Ask a question from the terminal
python -m app.chain "What university and degree is Amey pursuing?"

# 4. Run chunk-size evaluation (ensure the PDF named in eval/test_set.json is in data/)
python -m eval.run_eval
```

---

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Serves the chat web interface (`static/index.html`) |
| `GET` | `/document` | Returns the active indexed PDF filename and chunk count |
| `DELETE` | `/document` | Clears the active PDF from `data/` and Chroma |
| `POST` | `/upload` | Accepts a `.pdf` file, clears previous vectors, and indexes chunks into Chroma |
| `POST` | `/ask` | Accepts `{"question": "..."}` and returns `{"answer": "...", "sources": [...]}` |
| `POST` | `/ask/stream` | Streams SSE events (`token`, `sources`, `error`) for real-time chat responses |

Interactive API docs are available at **http://127.0.0.1:8000/docs**.

---

## Deployment Guide

Because this project runs `sentence-transformers` + PyTorch locally (`BAAI/bge-small-en-v1.5`), plan for **at least 2 GB of RAM** on your host (512 MB free-tier instances may run out of memory when loading PyTorch).

### Deploying on Render / Railway / Fly.io

1. Push the `AskDoc/` repository to GitHub (`.gitignore` already excludes `.env`, `.venv/`, `data/`, `chroma_db/`, and `chroma_db_bge/`).
2. Create a new **Web Service** pointing to your repo (with `AskDoc` as the root directory if needed).
3. **Build command:**
   ```bash
   pip install -r requirements.txt
   ```
4. **Start command:**
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
5. **Environment Variables:** Add `GOOGLE_API_KEY` in your hosting provider's dashboard (never commit `.env`).
6. *(Optional)* Attach a persistent disk mounted at `/app/chroma_db_bge` and `/app/data` if you want uploaded PDFs to survive container restarts.

### Optional `Dockerfile` (for containerized hosting)

```dockerfile
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
```

### Lightweight Free-Tier Tip

If you want to deploy on a **512 MB RAM** free tier, replace `HuggingFaceEmbeddings` in `app/ingest.py` with an API-based embedding model (such as `GoogleGenerativeAIEmbeddings`) and remove `sentence-transformers` / `torch` from `requirements.txt` to keep memory usage small.

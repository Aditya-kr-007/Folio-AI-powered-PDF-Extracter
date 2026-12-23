# Folio — AI-powered PDF Extracter

Upload multiple PDFs, ask a question, and check the answer against the
original passages and page numbers. Folio offers a separate general
knowledge answer when the documents lack supporting evidence.

[Open the public PDF chat demo](https://aditya-kr-117-folio-pdf-chat.static.hf.space/)

## Project layout

| Path | Purpose |
| --- | --- |
| `backend/app.py` | Start here. Each FastAPI route handles one browser action. |
| `backend/pdf.py` | Read PDF pages and split text into chunks with LangChain |
| `backend/gemini.py` | Create embeddings and ask Gemini for an answer |
| `backend/vector_store.py` | Save and search PDF chunks in Qdrant |
| `backend/rag.py` | Edit the prompts and see how page citations are assembled |
| `backend/schemas.py` | Pydantic models for questions, answers and sources |
| `backend/server.py` | Local settings, request limits and error handling |
| `backend/requirements.txt` | Local web app dependencies |
| `backend/worker/` | Public Gemini API and usage limits, maintained as a separate Sites Git checkout |
| `frontend/local/` | HTML, CSS and JavaScript served by FastAPI |
| `frontend/public/` | Hugging Face static site with browser PDF extraction |
| `frontend/package*.json` | Pinned PDF.js dependency for refreshing the browser reader |
| `tests/` | API tests and a synthetic PDF in `fixtures/` |
| `logs/` | Local server logs |

The local web app uses Qdrant. The public demo searches text in the browser
and sends selected passages to the Worker for Gemini answers. They have
separate frontends and do not share a document library.

## Follow one question through the local app

Start with `chat()` in [backend/app.py](backend/app.py). Suppose you ask
“What projects are on my résumé?”

1. **Retrieve.** Gemini converts the question to a list of numbers called an
   embedding. Qdrant compares it with the embeddings saved when you uploaded
   the PDF and returns up to eight similar chunks.
2. **Augment.** In [backend/rag.py](backend/rag.py), `build_prompt()` puts
   numbered passages next to your question. `PDF_PROMPT` tells Gemini to
   answer using those passages and identify the lines that support the answer.
3. **Generate.** In [backend/gemini.py](backend/gemini.py), `generate()` sends
   both messages to Gemini. The OpenAI Python client points to Google's API.
4. **Check and display.** `build_response()` validates the JSON with Pydantic
   and copies the cited lines from the retrieved text. If there is no supported
   answer, the browser offers a separate general knowledge request.

To follow an upload, start at `upload()` and then open
[backend/pdf.py](backend/pdf.py). Each chunk keeps its original page number
so an answer can point back to that page.

## Run in PowerShell

Run commands from the project root. Use the existing virtual environment
or create one with `py -m venv .venv`.
Install the web dependencies on a fresh machine.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

Set GEMINI_API_KEY in the root `.env` file using `.env.example` as a template.
Optional FastAPI variables are CHAT_MODEL
(default gemini-3.5-flash-lite) and QDRANT_URL (default http://127.0.0.1:6333).
Start Qdrant if it is stopped with `docker compose up -d`. The existing docker-compose.yml publishes
6333 on all interfaces and has no explicit persistent volume. Restrict it to
loopback and back up data before recreating an existing container.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8010
```

Open http://127.0.0.1:8010 and choose Add PDFs. Single uploads select that
document. Multiple uploads select the whole library. Choose a filename to
limit retrieval. Each question is independent. New chat clears the display.
The × button deletes that document's indexed chunks from the web collection.

## Data and limits

The local web app uses the `folio_gemini2_v1` Qdrant collection.
Uploading identical bytes reuses the existing entry. Updated files are new entries.
Remove outdated versions manually. Original files are not retained by the app.
Qdrant stores text, filenames, page numbers and vectors. Gemini receives extracted
text for embeddings, questions and retrieved passages for answering. Only the
question is sent for an optional general answer. Model calls may incur charges.

Upload text PDFs up to 15 MiB, 250 pages and 400 chunks each. Unlock encrypted
files and OCR scans first. Two uploads can run concurrently. Extraction runs in
worker threads and up to three embedding requests can overlap. Run one server
worker because concurrency limits and duplicate protection are process-local.

Search returns up to eight passages. The app copies cited lines directly
from retrieved passages. This cannot guarantee relevance or factual correctness.
A missed passage may also trigger the general knowledge offer.

## Public deployment

Only upload `frontend/public/` to the Hugging Face Space
`Aditya-kr-117/folio-pdf-chat`. The API is deployed separately through
Sites from `backend/worker/`. This repository includes a snapshot of the
Worker source. For your own deployment, create a Sites project and configure
`backend/worker/.openai/hosting.json` with your project ID and the D1 binding
`DB`. Keep the hosting manifest private. Configure GEMINI_API_KEY as a hosted
Worker secret. Never publish the project root or a local environment file.

The browser reader is bundled, so normal use requires no npm install.
To restore the pinned PDF.js files, run these commands from the project root.

```powershell
npm.cmd ci --prefix frontend --ignore-scripts --omit=optional
Copy-Item frontend/node_modules/pdfjs-dist/build/pdf.min.mjs frontend/public/pdf.js
Copy-Item frontend/node_modules/pdfjs-dist/build/pdf.worker.min.mjs frontend/public/pdf.worker.js
Copy-Item frontend/node_modules/pdfjs-dist/LICENSE frontend/public/LICENSE
```

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --check frontend/local/app.js
node --check frontend/public/app.js
node --check frontend/public/library.js
node --check backend/worker/worker/index.js
```

Tests use in-memory Qdrant and simulated Gemini responses. Keep FastAPI
local. Before public use add authentication, per-user storage isolation, rate
limits, sandboxed PDF parsing with resource limits, durable job processing,
HTTPS, restricted persistent Qdrant storage and monitoring.

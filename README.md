# Folio — AI-powered PDF Extracter

Upload multiple PDFs, ask a question, and check the answer against the original passages and page numbers. Folio offers a separate general knowledge answer when the documents lack supporting evidence.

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
| `frontend/ocr.mjs` | Local OCR helper for FastAPI using PDF.js and Tesseract.js |
| `frontend/public/scan.js` | Browser OCR for the live demo |
| `tests/` | API tests and synthetic text and image PDFs |
| `logs/` | Local server logs |

The local web app uses Qdrant. The public demo searches text in the browser
and sends selected passages to the Worker for Gemini answers. They have
separate frontends and do not share a document library.

## Try a screenshot question

Upload [ocr.pdf](tests/fixtures/ocr.pdf) and ask **What is the HAVING clause?**
The first page is a heading. The second contains a screenshot of SQL.
An example answer is “HAVING filters groups after aggregation. In this
example, only cities with more than 42 orders are returned.”

**Source:** `ocr.pdf`, pages 1–2. Expand **View supporting excerpts** to
check the text used in the answer. Only cited pages appear in the summary.

Both versions read selectable text first. Pages without text and image pages
with fewer than 60 text characters also go through English OCR at upload time.
Long scans take longer. Check numbers, symbols and handwritten text against
the original. Screenshots embedded in text-heavy pages may be missed.
The browser runs OCR locally. AI mode sends relevant text to Gemini through
the Worker. FastAPI sends extracted text to Gemini for embeddings.
For an old local index, remove the previous entry and upload the PDF again
to include OCR. This replaces its indexed data, so keep the original PDF.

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
Install the web dependencies on a fresh machine. Use Node.js 24 and npm
for the local OCR helper. Keep optional packages enabled for the canvas renderer.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd ci --prefix frontend --ignore-scripts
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
files first. Two uploads can run concurrently. Extraction runs in
worker threads and up to three embedding requests can overlap. Run one server
worker because concurrency limits and duplicate protection are process-local.

Local search retrieves up to eight similar passages and checks the next
page for examples after highly ranked short titles. The app copies cited lines directly
from retrieved passages. This cannot guarantee relevance or factual correctness.
A missed passage may also trigger the general knowledge offer.

## Private deployment on Render

[Deploy Folio to Render](https://render.com/deploy?repo=https://github.com/Aditya-kr-007/Folio-AI-powered-PDF-Extracter)

The Blueprint runs one free Docker web service. FastAPI serves
`frontend/local` and the API on the same HTTPS origin. The image includes
Node.js for OCR. Use the default onrender.com address.

1. Create a dedicated [Qdrant Cloud](https://cloud.qdrant.io/) cluster and a
   database API key with permission to create collections, read and write.
   Extracted text and embeddings persist there. Local documents do not migrate.
2. Open the deployment link, grant repository access if requested, and enter
   `GEMINI_API_KEY`, `QDRANT_URL` (HTTPS cluster endpoint including port 6333)
   and `QDRANT_API_KEY` in Render. Review the plan and deploy.
3. In the service's Environment page, reveal the generated `FOLIO_PASSWORD`.
   Sign in at the service URL with username `folio` and that password.
4. Upload [test.pdf](tests/fixtures/test.pdf) and ask what the projects include.
   Check for a flight planner on page 1. The public `/healthz` check only
   confirms that the app is running. It does not call Gemini or Qdrant.

Keep the login private. Everyone with it can read and delete the whole
library and spend Gemini quota. Use trusted PDFs only. Large scans can
exceed the free instance's memory. The existing public demo is independent.

## Public deployment

Only upload `frontend/public/` to the Hugging Face Space
`Aditya-kr-117/folio-pdf-chat`. The API is deployed separately through
Sites from `backend/worker/`. This repository includes a snapshot of the
Worker source. For your own deployment, create a Sites project and configure
`backend/worker/.openai/hosting.json` with your project ID and the D1 binding
`DB`. Keep the hosting manifest private. Configure GEMINI_API_KEY as a hosted
Worker secret. Never publish the project root or a local environment file.

The static demo bundles its PDF reader and OCR engine. Visitors need no
installation. To restore the browser assets after installing dependencies,
run these commands from the project root.

```powershell
node frontend/bundle-ocr.mjs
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
private. Before public use add individual accounts, per-user storage isolation, rate
limits, sandboxed PDF parsing with resource limits, durable job processing,
HTTPS, restricted persistent Qdrant storage and monitoring.

"""Start here. FastAPI connects the browser to the PDF and chat functions."""
from uuid import UUID

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles

from . import gemini, pdf, rag, server, vector_store
from .schemas import GeneralResponse, NotFoundResponse, PDFResponse, Question

app = FastAPI(title="Folio", docs_url=None, redoc_url=None, openapi_url=None)
server.configure(app)


@app.get("/healthz")
async def health():
    return {"status": "ok"}


@app.post("/api/documents")
async def upload(file: UploadFile):
    """Read the PDF, split it into chunks, and store their embeddings in Qdrant."""
    return await pdf.index_pdf(file)


@app.get("/api/documents")
async def list_documents():
    return await vector_store.documents()


@app.delete("/api/documents/{doc}")
async def remove(doc: UUID):
    await vector_store.delete(doc)
    return {"removed": str(doc)}


@app.post("/api/chat", response_model=PDFResponse | NotFoundResponse)
async def chat(body: Question):
    """Answer a question using the selected PDF or the whole library."""
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Enter a question.")

    # 1. Retrieve chunks whose meaning is close to the question.
    if not await vector_store.library_exists():
        raise HTTPException(409, "Add a PDF first.")
    question_vector = await gemini.embed_question(question)
    passages = await vector_store.search(question_vector, body.document)

    # 2. Augment the question with the retrieved PDF text.
    prompt = rag.build_prompt(question, passages)

    # 3. Generate an answer and attach the exact lines Gemini cited.
    reply = await gemini.generate(rag.PDF_PROMPT, prompt, json_mode=True)
    return rag.build_response(reply, passages)


@app.post("/api/general", response_model=GeneralResponse)
async def general(body: Question):
    """Only called when the user explicitly chooses a general answer."""
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Enter a question.")
    answer = await gemini.generate(rag.GENERAL_PROMPT, question)
    return GeneralResponse(answer=answer)


# Register the frontend last so FastAPI checks the API routes first.
frontend = server.ROOT / "frontend" / "local"
app.mount("/", StaticFiles(directory=frontend, html=True), name="web")

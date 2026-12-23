"""Read uploaded PDFs, split each page with LangChain, and index the chunks."""
import asyncio
import hashlib
import json
import subprocess
from io import BytesIO
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, UploadFile
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from . import gemini, vector_store
from .server import MAX_PDF_BYTES, ROOT

uploads = asyncio.Semaphore(2)
pending = set()


async def index_pdf(file: UploadFile):
    async with uploads:
        name = Path((file.filename or "").replace("\\", "/")).name
        if not name.lower().endswith(".pdf") or len(name) > 200:
            raise HTTPException(422, "Choose a PDF with a shorter .pdf filename.")
        data = await file.read(MAX_PDF_BYTES + 1)
        if len(data) > MAX_PDF_BYTES:
            raise HTTPException(413, "Maximum file size is 15 MB.")

        # The same PDF gets the same ID, even if someone renames the file.
        document_id = UUID(bytes=hashlib.sha256(data).digest()[:16], version=4)
        if document_id in pending:
            raise HTTPException(409, "This PDF is already being indexed.")

        pending.add(document_id)
        try:
            return await index_new_document(document_id, name, data)
        finally:
            pending.discard(document_id)


async def index_new_document(document_id, name, data):
    if await vector_store.contains(document_id):
        return {"id": str(document_id), "duplicate": True}

    # PDF parsing is synchronous. Run it in a thread so chat can keep responding.
    pages, chunks = await asyncio.to_thread(extract, data)
    texts = [text for page, text in chunks]
    vectors = await gemini.embed(texts)

    info = {"id": str(document_id), "name": name, "pages": pages, "chunks": len(chunks)}
    await vector_store.save(document_id, info, chunks, vectors)
    return dict(info, duplicate=False)


def read_screenshots(data, page_numbers):
    """Send only the requested page numbers to the local Node OCR helper."""
    try:
        result = subprocess.run(
            ["node", str(ROOT / "frontend" / "ocr.mjs"), json.dumps(page_numbers)],
            input=data, capture_output=True, check=True, timeout=600,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HTTPException(
            503, "OCR failed. Check Node.js and run npm ci --prefix frontend."
        ) from None


def extract(data):
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "Invalid PDF header.")
    # Overlap keeps nearby context when a sentence crosses a chunk boundary.
    splitter = RecursiveCharacterTextSplitter(chunk_size=1100, chunk_overlap=200)
    chunks = []
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise HTTPException(422, "Unlock this PDF before uploading.")
        pages = len(reader.pages)
        if pages > 250:
            raise HTTPException(413, "Choose a PDF with at most 250 pages.")
        texts = []
        scan_pages = []
        for page_number, page in enumerate(reader.pages, start=1):
            text = page.extract_text().strip()
            texts.append(text)
            if not text or (len(text) < 60 and len(page.images)):
                scan_pages.append(page_number)

        if scan_pages:
            recognized = read_screenshots(data, scan_pages)
            for number in scan_pages:
                extra = recognized.get(str(number), "")
                if extra and extra not in texts[number - 1]:
                    texts[number - 1] = (texts[number - 1] + "\n" + extra).strip()

        for page_number, text in enumerate(texts, start=1):
            for chunk in splitter.split_text(text):
                chunks.append((page_number, chunk))
            if len(chunks) > 400:
                raise HTTPException(413, "Too much text. Split the PDF into smaller files.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Unable to read this PDF.") from None
    if not chunks:
        raise HTTPException(422, "No readable text found after OCR.")
    return pages, chunks

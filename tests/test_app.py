import asyncio
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch, AsyncMock

import httpx2
from fastapi.testclient import TestClient
from openai import APITimeoutError
from pydantic import ValidationError
from qdrant_client import AsyncQdrantClient
from backend import app, gemini, pdf, schemas, vector_store


class WorkspaceTests(unittest.TestCase):
    def test_gemini_timeout(self):
        timeout = APITimeoutError(request=httpx2.Request("POST", "https://example.org"))
        with (
            patch.object(gemini, "generate", side_effect=timeout),
            TestClient(app.app, base_url="http://localhost") as client,
            self.assertLogs(level="WARNING"),
        ):
            response = client.post("/api/general", headers={"X-Folio": "1"},
                                   json={"question": "Example?"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("Gemini timed out", response.json()["detail"])

    def test_missing_chunk_payload(self):
        result = SimpleNamespace(points=[SimpleNamespace(payload=None)])
        with (
            patch.object(vector_store, "database") as db,
            patch.object(vector_store, "library_exists", return_value=True),
            patch.object(gemini, "embed_question", return_value=[1.0]),
            TestClient(app.app, base_url="http://localhost") as client,
        ):
            db.return_value.query_points = AsyncMock(return_value=result)
            response = client.post("/api/chat", headers={"X-Folio": "1"},
                                   json={"question": "Example?"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("Missing document metadata", response.json()["detail"])

    def test_title_retrieves_example_from_same_pdf(self):
        async def run():
            db = AsyncQdrantClient(":memory:")
            with patch.object(vector_store, "database", return_value=db):
                doc = uuid4()
                info = {"id": str(doc), "name": "slides.pdf", "pages": 10, "chunks": 10}
                chunks = [(1, "HAVING Clause"), (2, "HAVING COUNT(*) > 42")]
                chunks.extend((i, "Long passage " * 10) for i in range(3, 11))
                # The example ranks last by similarity but follows the best heading.
                vectors = [[1., 0.], [-1., 0.]] + [[0., 1.]] * 8
                await vector_store.save(doc, info, chunks, vectors)
                passages = await vector_store.search([1., 0.], doc)
                self.assertEqual(passages[0]["page"], 1)
                self.assertEqual(passages[-1]["text"], "HAVING COUNT(*) > 42")
            await db.close()
        asyncio.run(run())

    def test_ocr_example_on_following_page(self):
        fixture = Path(__file__).parent / "fixtures" / "ocr.pdf"
        pages, chunks = pdf.extract(fixture.read_bytes())
        self.assertEqual(pages, 2)
        self.assertEqual(chunks[0], (1, "HAVING Clause"))
        self.assertEqual(chunks[1][0], 2)
        self.assertIn("HAVING COUNT(*) > 42", chunks[1][1])

    def test_pdf_extraction(self):
        fixture = Path(__file__).parent / "fixtures" / "test.pdf"
        pages, chunks = pdf.extract(fixture.read_bytes())
        self.assertEqual(pages, 1)
        self.assertEqual(chunks, [(1, "Projects include a flight planner")])

    def test_response_contract(self):
        with self.assertRaises(ValidationError):
            schemas.PDFResponse(answer="Unsupported", sources=[])
        with self.assertRaises(ValidationError):
            schemas.PageSource(name="file.pdf", page=0, text="Excerpt")
        with self.assertRaises(ValidationError):
            schemas.GeneralResponse(answer="Example", sources=[schemas.PageSource(name="file.pdf", page=1, text="Excerpt")])

    def test_library(self):
        db = AsyncQdrantClient(":memory:")
        ai = SimpleNamespace(embeddings=SimpleNamespace(), chat=SimpleNamespace(completions=SimpleNamespace()))
        async def embeddings(input, **options):
            return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=[1., float(i)])
                                         for i in reversed(range(len(input)))])
        ai.embeddings.create = embeddings
        ai.chat.completions.create = AsyncMock(return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"answer":"Example","citations":[{"source":1,"start":1,"end":1},{"source":2,"start":1,"end":1}]}'))]))
        with (
            patch.object(vector_store, "database", return_value=db),
            patch.object(gemini, "get_client", return_value=ai),
            TestClient(app.app, base_url="http://localhost") as client,
        ):
            self.assertEqual(client.get("/").status_code, 200)
            for asset in ("app.js", "style.css"):
                self.assertEqual(client.get("/" + asset).status_code, 200)
            for private in (".env", "backend/app.py", "tests/fixtures/test.pdf"):
                self.assertEqual(client.get("/" + private).status_code, 404)
            self.assertEqual(client.get("/api/documents").status_code, 403)
            client.headers["X-Folio"] = "1"
            self.assertEqual(client.post("/api/chat", json={"question":"test"}).status_code, 409)
            def upload(data):
                return client.post("/api/documents", files={"file": ("test.pdf", data, "application/pdf")})
            self.assertEqual(upload(b"bad").status_code, 422)
            with patch.object(pdf, "extract", return_value=(2, [(1,"one\nother\nextra"), (2,"two")])):
                first = upload(b"%PDF-a").json()
                self.assertTrue(upload(b"%PDF-a").json()["duplicate"])
                upload(b"%PDF-b")
            self.assertEqual(len(client.get("/api/documents").json()), 2)
            reply = client.post("/api/chat", json={"question":"test","document":first["id"]}).json()
            self.assertEqual(len(reply["sources"]), 2)
            self.assertEqual(reply["answer"], "Example")
            messages = ai.chat.completions.create.call_args.kwargs["messages"]
            self.assertIn("Source 1 (test.pdf, page 1)\n1: one", messages[1]["content"])
            self.assertIn("Question: test", messages[1]["content"])
            message = ai.chat.completions.create.return_value.choices[0].message
            self.assertEqual(reply["sources"], [
                {"name":"test.pdf", "page":1, "text":"one"},
                {"name":"test.pdf", "page":2, "text":"two"},
            ])
            message.content = '{"answer":"Grouped","citations":[{"source":1,"start":1,"end":1},{"source":1,"start":3,"end":3},{"source":1,"start":1,"end":1}]}'
            grouped = client.post("/api/chat", json={"question":"test","document":first["id"]}).json()
            self.assertEqual(grouped["sources"], [{"name":"test.pdf", "page":1, "text":"one\n\n…\n\nextra"}])
            message.content = '{"answer":"Invented","citations":[{"source":1,"start":1,"end":9}]}'
            self.assertEqual(client.post("/api/chat", json={"question":"bad citation"}).status_code, 502)
            message.content = '{"answer":"","citations":[]}'
            self.assertFalse(client.post("/api/chat", json={"question":"unknown"}).json()["found"])
            self.assertEqual(ai.chat.completions.create.await_count, 4)
            message.content = "Independent answer"
            self.assertEqual(client.post("/api/general", json={"question":"unknown"}).json()["mode"], "general")
            self.assertEqual(client.delete("/api/documents/" + first["id"]).status_code, 200)
            self.assertEqual(len(client.get("/api/documents").json()), 1)

    def test_batch_order(self):
        async def run():
            async def create(input, **kwargs):
                await asyncio.sleep(0.01 if input[0] == 0 else 0)
                return SimpleNamespace(data=[SimpleNamespace(index=i or None, embedding=[input[i]])
                                             for i in reversed(range(len(input)))])
            with patch.object(gemini, "get_client") as ai:
                ai.return_value.embeddings.create = create
                self.assertEqual(await gemini.embed(list(range(65))), [[i] for i in range(65)])
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()

import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import app, server


class RenderTests(unittest.TestCase):
    settings = dict(RENDER="true", RENDER_EXTERNAL_HOSTNAME="folio.onrender.com",
                    FOLIO_PASSWORD="test", GEMINI_API_KEY="test",
                    QDRANT_URL="https://example.org:6333", QDRANT_API_KEY="test")

    def test_host_and_login(self):
        hosted = FastAPI()
        with patch.dict(os.environ, self.settings):
            server.configure(hosted)
        hosted.mount("/", app.app.router)
        with TestClient(hosted, base_url="https://folio.onrender.com") as client:
            self.assertEqual(client.get("/healthz").status_code, 200)
            self.assertEqual(client.get("/", headers={"Host": "example.org"}).status_code, 400)
            self.assertEqual(client.get("/").status_code, 401)
            self.assertEqual(client.get("/api/documents", headers={"x-folio": "1"}).status_code, 401)
            self.assertEqual(client.get("/", auth=("folio", "bad")).status_code, 401)
            self.assertEqual(client.get("/", auth=("folio", "test")).status_code, 200)
            self.assertEqual(client.get("/api/documents", auth=("folio", "test")).status_code, 403)

    def test_missing_password_and_insecure_storage(self):
        with patch.dict(os.environ, self.settings):
            os.environ["FOLIO_PASSWORD"] = ""
            with self.assertRaisesRegex(RuntimeError, "FOLIO_PASSWORD"):
                server.configure(FastAPI())
            os.environ["FOLIO_PASSWORD"] = "test"
            os.environ["QDRANT_URL"] = "http://example.org"
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                server.configure(FastAPI())

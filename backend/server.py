"""Local server settings, request limits and error messages."""
import base64
import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from openai import APIConnectionError, APIError, APITimeoutError
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
MAX_PDF_BYTES = 15 * 1024 * 1024


def configure(app: FastAPI):
    hosts = ["localhost", "127.0.0.1"]
    password = os.getenv("FOLIO_PASSWORD")
    if os.getenv("RENDER") == "true":
        for key in ("RENDER_EXTERNAL_HOSTNAME", "FOLIO_PASSWORD", "GEMINI_API_KEY",
                    "QDRANT_URL", "QDRANT_API_KEY"):
            if not os.getenv(key, "").strip():
                raise RuntimeError(f"Missing Render setting: {key}")
        hosts.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
    if os.getenv("QDRANT_API_KEY") and not os.getenv("QDRANT_URL", "").startswith("https://"):
        raise RuntimeError("Use an HTTPS QDRANT_URL with QDRANT_API_KEY.")
    app.state.authorization = (
        b"Basic " + base64.b64encode(f"folio:{password}".encode()) if password else None
    )
    app.middleware("http")(protect)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    app.add_exception_handler(APIError, provider_failure)
    app.add_exception_handler(Exception, failed)


async def protect(request: Request, call_next):
    expected = request.app.state.authorization
    if expected and request.url.path != "/healthz":
        supplied = request.headers.get("authorization", "").encode()
        if not secrets.compare_digest(supplied, expected):
            return JSONResponse({"detail": "Sign in to Folio."}, 401, headers={
                "WWW-Authenticate": 'Basic realm="Folio"', "Cache-Control": "no-store"
            })
    # Require a same-origin script for API access. No cross-origin permissions.
    if request.url.path.startswith("/api/") and request.headers.get("x-folio") != "1":
        return JSONResponse({"detail": "Open the Folio web app."}, 403)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > MAX_PDF_BYTES + 65536:
            return JSONResponse({"detail": "Request exceeds the 15 MB limit."}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


async def provider_failure(request: Request, error: Exception):
    status = getattr(error, "status_code", None)
    logging.warning("Gemini: %s HTTP %s", type(error).__name__, status)
    if isinstance(error, APITimeoutError):
        message = "Gemini timed out. Please retry."
    elif isinstance(error, APIConnectionError):
        message = "The server cannot reach Gemini. Check server network access."
    elif status == 429:
        message = "Gemini rate or quota limit reached. Check your quota and retry later."
    elif status in (401, 403):
        message = "Gemini denied access. Check the API key and permissions."
    elif status == 404:
        message = "Gemini model unavailable. Check the configured model."
    else:
        message = f"Gemini request failed (HTTP {status or 'unknown'})."
    return JSONResponse({"detail": message}, 503)


async def failed(request: Request, error: Exception):
    logging.error("Request failed: %s", type(error).__name__)
    message = "Storage unavailable. Check Qdrant and the server logs."
    return JSONResponse({"detail": message}, 503)

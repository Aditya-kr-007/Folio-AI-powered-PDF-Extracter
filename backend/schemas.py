"""Pydantic checks the question, Gemini's JSON, and the response sent to the browser."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # None means the user selected All documents.
    document: UUID | None = None


class Citation(BaseModel, extra="forbid"):
    # Gemini counts passages and lines starting at 1.
    source: int = Field(ge=1)
    start: int = Field(ge=1)
    end: int = Field(ge=1)


class GroundedAnswer(BaseModel, extra="forbid"):
    answer: str
    citations: list[Citation]


class PageSource(BaseModel):
    name: str = Field(min_length=1, description="Original PDF filename")
    page: int = Field(ge=1, description="One-based PDF page number")
    text: str = Field(min_length=1, description="Relevant passages copied from this page")


class PDFResponse(BaseModel):
    answer: str = Field(min_length=1)
    found: Literal[True] = True
    sources: list[PageSource] = Field(min_length=1)


class NotFoundResponse(BaseModel):
    answer: str = "I couldn’t find an answer in the provided PDF(s). Would you like an answer from general knowledge?"
    found: Literal[False] = False
    sources: list[PageSource] = Field(default_factory=list, max_length=0)


class GeneralResponse(BaseModel):
    answer: str = Field(min_length=1)
    mode: Literal["general"] = "general"
    sources: list[PageSource] = Field(default_factory=list, max_length=0)

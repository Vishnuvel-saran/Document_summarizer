from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator


ClauseCategory = Literal[
    "payment",
    "termination",
    "penalty",
    "obligation",
    "restriction",
    "liability",
    "deadline",
    "exception",
    "other",
]
ImportanceLevel = Literal["low", "medium", "high"]


class ExtractedClause(BaseModel):
    category: ClauseCategory
    title: str
    clause_text: str
    explanation: str
    importance: ImportanceLevel
    chunk_id: str
    page_number: int | None = None

    @field_validator("title", "explanation", "chunk_id")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field must not be blank.")
        return value.strip()

    @field_validator("clause_text")
    @classmethod
    def clause_text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Clause text must not be blank.")
        return value


class DocumentExtractionResponse(BaseModel):
    document_id: str
    clauses: list[ExtractedClause]

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.retrieval import RetrievalMode


class ChatAskRequest(BaseModel):
    document_id: UUID
    conversation_id: UUID | None = None
    question: str
    retrieval_mode: RetrievalMode = "hybrid"

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Question must not be blank.")
        return value.strip()


class ChatCitation(BaseModel):
    chunk_id: str
    page_number: int | None = None
    section_title: str | None = None
    quote: str = Field(min_length=1, max_length=500)


class ChatAskResponse(BaseModel):
    answer: str
    citations: list[ChatCitation]
    insufficient_evidence: bool
    conversation_id: str
    message_id: str

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


DocumentStatus = Literal["uploaded", "processing", "ready", "failed", "deleting"]


class DocumentRecord(BaseModel):
    id: UUID
    filename: str
    file_type: Literal["pdf", "docx"]
    status: DocumentStatus
    created_at: datetime
    updated_at: datetime
    processing_error: str | None = None


class DocumentListResponse(BaseModel):
    documents: list[DocumentRecord]


class DocumentEvidenceResponse(BaseModel):
    chunk_id: str
    document_id: str
    content: str
    page_number: int | None = None
    page_start: int | None = None
    page_end: int | None = None
    section_title: str | None = None

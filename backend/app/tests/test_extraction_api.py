from __future__ import annotations

import json
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import (
    app,
    get_answer_client,
    get_document_analysis_cache_repository,
)
from app.repositories.document_chunk_repository import DocumentChunkRepository
from app.repositories.document_analysis_cache_repository import (
    DocumentAnalysisCacheRepository,
)


client = TestClient(app)


class ReplyClient:
    def complete(self, messages: list[dict], **kwargs: object) -> str:
        return json.dumps(
            {
                "findings": [
                    {
                        "category": "payment",
                        "title": "Payment due date",
                        "clause_text": "Payment is due within 30 days.",
                        "explanation": "Payment must be made within 30 days.",
                        "chunk_id": "c1",
                    }
                ]
            }
        )


def test_extract_route_requires_authentication() -> None:
    response = client.post(f"/api/v1/documents/{uuid4()}/extract")

    assert response.status_code == 401


def test_extract_route_hides_another_users_document() -> None:
    repository = MagicMock(spec=DocumentChunkRepository)
    repository.get_owned_document.return_value = None
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user-123"}
    app.dependency_overrides[DocumentChunkRepository] = lambda: repository
    app.dependency_overrides[get_answer_client] = lambda: ReplyClient()
    try:
        response = client.post(f"/api/v1/documents/{uuid4()}/extract")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404


def test_extract_route_returns_structured_findings() -> None:
    document_id = str(uuid4())
    repository = MagicMock(spec=DocumentChunkRepository)
    repository.get_owned_document.return_value = {
        "id": document_id,
        "status": "ready",
        "processing_fingerprint": "fingerprint-1",
    }
    repository.list_chunks.return_value = [
        {
            "id": "c1",
            "document_id": document_id,
            "content": "Payment is due within 30 days.",
            "page_number": 3,
        }
    ]
    analysis_cache = MagicMock(spec=DocumentAnalysisCacheRepository)
    analysis_cache.get_cached_response.return_value = None
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user-123"}
    app.dependency_overrides[DocumentChunkRepository] = lambda: repository
    app.dependency_overrides[get_document_analysis_cache_repository] = lambda: analysis_cache
    app.dependency_overrides[get_answer_client] = lambda: ReplyClient()
    try:
        response = client.post(f"/api/v1/documents/{document_id}/extract")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "document_id": document_id,
        "clauses": [
            {
                "category": "payment",
                "title": "Payment due date",
                "clause_text": "Payment is due within 30 days.",
                "explanation": "Payment must be made within 30 days.",
                "importance": "medium",
                "chunk_id": "c1",
                "page_number": 3,
            }
        ],
    }
    analysis_cache.save_response.assert_called_once()


def test_extract_route_returns_cached_clauses_without_calling_model() -> None:
    document_id = str(uuid4())
    repository = MagicMock(spec=DocumentChunkRepository)
    repository.get_owned_document.return_value = {
        "id": document_id,
        "status": "ready",
        "processing_fingerprint": "fingerprint-1",
    }
    cached_response = {
        "document_id": document_id,
        "clauses": [
            {
                "category": "payment",
                "title": "Payment due date",
                "clause_text": "Payment is due within 30 days.",
                "explanation": "Payment must be made within 30 days.",
                "importance": "medium",
                "chunk_id": "c1",
                "page_number": 3,
            }
        ],
    }
    analysis_cache = MagicMock(spec=DocumentAnalysisCacheRepository)
    analysis_cache.get_cached_response.return_value = cached_response
    answer_client = MagicMock()
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user-123"}
    app.dependency_overrides[DocumentChunkRepository] = lambda: repository
    app.dependency_overrides[get_document_analysis_cache_repository] = lambda: analysis_cache
    app.dependency_overrides[get_answer_client] = lambda: answer_client
    try:
        response = client.post(f"/api/v1/documents/{document_id}/extract")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == cached_response
    repository.list_chunks.assert_not_called()
    answer_client.complete.assert_not_called()


def test_extract_route_explains_evidence_validation_failure_safely() -> None:
    document_id = str(uuid4())
    repository = MagicMock(spec=DocumentChunkRepository)
    repository.get_owned_document.return_value = {"id": document_id, "status": "ready"}
    repository.list_chunks.return_value = [
        {
            "id": "c1",
            "document_id": document_id,
            "content": "The original clause is stored here.",
            "page_number": 3,
        }
    ]
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user-123"}
    app.dependency_overrides[DocumentChunkRepository] = lambda: repository
    app.dependency_overrides[get_answer_client] = lambda: ReplyClient()
    try:
        response = client.post(f"/api/v1/documents/{document_id}/extract")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 502
    assert response.json() == {
        "detail": "Model returned clause text that is not present in its source chunk."
    }

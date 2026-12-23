from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app, get_storage_service
from app.repositories.document_chunk_repository import DocumentChunkRepository
from app.services.storage_service import SupabaseStorageService


client = TestClient(app)


def _record(document_id: str) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    return {
        "id": UUID(document_id),
        "filename": "sample.pdf",
        "file_type": "pdf",
        "status": "ready",
        "storage_path": f"owner-1/{document_id}/sample.pdf",
        "created_at": now,
        "updated_at": now,
        "processing_error": None,
    }


def _repository() -> MagicMock:
    repository = MagicMock(spec=DocumentChunkRepository)
    app.dependency_overrides[get_current_user] = lambda: {"sub": "owner-1"}
    app.dependency_overrides[DocumentChunkRepository] = lambda: repository
    return repository


def test_list_documents_requires_authentication() -> None:
    app.dependency_overrides.clear()
    response = client.get("/api/v1/documents")

    assert response.status_code == 401


def test_list_documents_returns_only_repository_owner_scope() -> None:
    repository = _repository()
    document_id = str(uuid4())
    repository.list_owned_documents.return_value = [_record(document_id)]
    try:
        response = client.get("/api/v1/documents")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["documents"][0]["id"] == document_id
    repository.list_owned_documents.assert_called_once_with("owner-1")


def test_get_document_hides_unowned_documents() -> None:
    repository = _repository()
    repository.get_owned_document.return_value = None
    try:
        response = client.get(f"/api/v1/documents/{uuid4()}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404


def test_get_document_returns_owned_document_status() -> None:
    repository = _repository()
    document_id = str(uuid4())
    repository.get_owned_document.return_value = _record(document_id)
    try:
        response = client.get(f"/api/v1/documents/{document_id}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["id"] == document_id
    assert response.json()["status"] == "ready"
    repository.get_owned_document.assert_called_once_with(document_id, "owner-1")


def test_get_document_evidence_returns_owner_scoped_source_chunk() -> None:
    repository = _repository()
    document_id = str(uuid4())
    chunk_id = str(uuid4())
    repository.get_owned_chunk.return_value = {
        "id": chunk_id,
        "document_id": document_id,
        "content": "The tenant must give thirty days' notice.",
        "page_number": 4,
        "page_start": 4,
        "page_end": 4,
        "section_title": "Termination",
    }
    try:
        response = client.get(
            f"/api/v1/documents/{document_id}/chunks/{chunk_id}"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "content": "The tenant must give thirty days' notice.",
        "page_number": 4,
        "page_start": 4,
        "page_end": 4,
        "section_title": "Termination",
    }
    repository.get_owned_chunk.assert_called_once_with(
        document_id, chunk_id, "owner-1"
    )


def test_get_document_evidence_hides_unowned_or_unknown_chunks() -> None:
    repository = _repository()
    repository.get_owned_chunk.return_value = None
    try:
        response = client.get(
            f"/api/v1/documents/{uuid4()}/chunks/{uuid4()}"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404


def test_delete_document_removes_storage_then_owner_scoped_record() -> None:
    repository = _repository()
    storage = MagicMock(spec=SupabaseStorageService)
    document_id = str(uuid4())
    repository.get_owned_document.return_value = _record(document_id)
    repository.mark_deleting.return_value = True
    repository.delete_owned_document.return_value = True
    app.dependency_overrides[get_storage_service] = lambda: storage
    try:
        response = client.delete(f"/api/v1/documents/{document_id}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 204
    storage.delete_document.assert_called_once_with(
        f"owner-1/{document_id}/sample.pdf"
    )
    repository.mark_deleting.assert_called_once_with(document_id, "owner-1")
    repository.delete_owned_document.assert_called_once_with(document_id, "owner-1")


def test_delete_document_does_not_remove_record_when_storage_delete_fails() -> None:
    repository = _repository()
    storage = MagicMock(spec=SupabaseStorageService)
    storage.delete_document.side_effect = RuntimeError("Storage unavailable")
    document_id = str(uuid4())
    repository.get_owned_document.return_value = _record(document_id)
    repository.mark_deleting.return_value = True
    app.dependency_overrides[get_storage_service] = lambda: storage
    try:
        response = client.delete(f"/api/v1/documents/{document_id}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    repository.mark_deleting.assert_called_once_with(document_id, "owner-1")
    repository.delete_owned_document.assert_not_called()


def test_delete_document_can_retry_after_storage_failure() -> None:
    repository = _repository()
    storage = MagicMock(spec=SupabaseStorageService)
    storage.delete_document.side_effect = [RuntimeError("temporary"), None]
    document_id = str(uuid4())
    repository.get_owned_document.return_value = _record(document_id)
    repository.mark_deleting.return_value = True
    repository.delete_owned_document.return_value = True
    app.dependency_overrides[get_storage_service] = lambda: storage
    try:
        first_response = client.delete(f"/api/v1/documents/{document_id}")
        second_response = client.delete(f"/api/v1/documents/{document_id}")
    finally:
        app.dependency_overrides.clear()

    assert first_response.status_code == 503
    assert second_response.status_code == 204
    assert storage.delete_document.call_count == 2
    assert repository.delete_owned_document.call_count == 1


def test_delete_document_keeps_deletion_pending_when_database_cleanup_fails() -> None:
    repository = _repository()
    storage = MagicMock(spec=SupabaseStorageService)
    document_id = str(uuid4())
    repository.get_owned_document.return_value = _record(document_id)
    repository.mark_deleting.return_value = True
    repository.delete_owned_document.side_effect = RuntimeError("database unavailable")
    app.dependency_overrides[get_storage_service] = lambda: storage
    try:
        response = client.delete(f"/api/v1/documents/{document_id}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    storage.delete_document.assert_called_once_with(
        f"owner-1/{document_id}/sample.pdf"
    )
    repository.delete_owned_document.assert_called_once_with(document_id, "owner-1")


def test_delete_document_hides_unowned_documents() -> None:
    repository = _repository()
    storage = MagicMock(spec=SupabaseStorageService)
    app.dependency_overrides[get_storage_service] = lambda: storage
    repository.get_owned_document.return_value = None
    try:
        response = client.delete(f"/api/v1/documents/{uuid4()}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    repository.mark_deleting.assert_not_called()
    storage.delete_document.assert_not_called()

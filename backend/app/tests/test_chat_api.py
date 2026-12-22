from __future__ import annotations

import json
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import (
    app,
    get_answer_client,
    get_chat_retrieval_service,
)
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.document_chunk_repository import (
    DocumentChunkRepository,
    EmbeddingModelMismatchError,
)
from app.schemas.retrieval import RetrievalResult
from app.services.answer.client import AnswerClientError


client = TestClient(app)


class ReplyClient:
    def __init__(self, replies: list[str] | None = None) -> None:
        self.replies = iter(replies or [])
        self.calls: list[list[dict]] = []

    def complete(self, messages: list[dict], **kwargs: object) -> str:
        self.calls.append(messages)
        return next(self.replies)


def _retrieved_chunk(
    chunk_id: str = "chunk-1",
    content: str = "The tenant must give thirty days' written notice.",
) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        content=content,
        page_number=4,
        page_start=4,
        page_end=4,
        section_title="Termination",
        block_type="paragraph",
        source_block_indices=[0],
        source_metadata={},
        rank=1,
        retrieval_mode="hybrid",
    )


def _answer_reply(chunk_id: str = "chunk-1") -> str:
    return json.dumps(
        {
            "answer": "The tenant must give thirty days' written notice.",
            "insufficient_evidence": False,
            "citations": [
                {
                    "chunk_id": chunk_id,
                    "quote": "The tenant must give thirty days' written notice.",
                }
            ],
        }
    )


def _overrides(
    document_id: str,
    *,
    retrieval_service: MagicMock | None = None,
    chat_client: ReplyClient | None = None,
    conversation_repository: MagicMock | None = None,
) -> tuple[MagicMock, MagicMock, MagicMock]:
    document_repository = MagicMock(spec=DocumentChunkRepository)
    document_repository.get_owned_document.return_value = {
        "id": document_id,
        "status": "ready",
    }

    retrieval = (
        retrieval_service if retrieval_service is not None else MagicMock()
    )
    if retrieval_service is None:
        retrieval.search.return_value = [_retrieved_chunk()]

    conversations = (
        conversation_repository
        if conversation_repository is not None
        else MagicMock(spec=ConversationRepository)
    )
    if conversation_repository is None:
        conversations.get_recent_messages.return_value = []
        conversations.persist_exchange.return_value = {
            "conversation_id": str(uuid4()),
            "user_message_id": str(uuid4()),
            "assistant_message_id": str(uuid4()),
        }

    app.dependency_overrides[get_current_user] = lambda: {"sub": "user-123"}
    app.dependency_overrides[DocumentChunkRepository] = lambda: document_repository
    app.dependency_overrides[ConversationRepository] = lambda: conversations
    app.dependency_overrides[get_chat_retrieval_service] = lambda: retrieval
    app.dependency_overrides[get_answer_client] = lambda: (
        chat_client if chat_client is not None else ReplyClient([_answer_reply()])
    )
    return document_repository, conversations, retrieval


def test_chat_ask_requires_authentication() -> None:
    response = client.post(
        "/api/v1/chat/ask",
        json={"document_id": str(uuid4()), "question": "What is the notice period?"},
    )
    assert response.status_code == 401


def test_get_document_chat_returns_latest_persisted_messages() -> None:
    document_id = str(uuid4())
    conversation_id = str(uuid4())
    message_id = str(uuid4())
    document_repository, conversations, _ = _overrides(document_id)
    conversations.get_latest_conversation_history.return_value = {
        "conversation_id": conversation_id,
        "messages": [
            {
                "id": message_id,
                "role": "assistant",
                "content": "Thirty days.",
                "evidence": [
                    {
                        "chunk_id": "chunk-1",
                        "page_number": 4,
                        "section_title": "Termination",
                        "quote": "Thirty days' written notice.",
                    }
                ],
                "created_at": "2026-12-22T10:01:00Z",
            }
        ],
    }
    try:
        response = client.get(f"/api/v1/documents/{document_id}/chat")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["conversation_id"] == conversation_id
    assert response.json()["messages"][0]["id"] == message_id
    assert response.json()["messages"][0]["evidence"][0]["quote"] == (
        "Thirty days' written notice."
    )
    conversations.get_latest_conversation_history.assert_called_once_with(
        document_id, "user-123"
    )
    document_repository.get_owned_document.assert_called_once_with(
        document_id, "user-123"
    )


def test_get_document_chat_returns_empty_for_owned_document_without_history() -> None:
    document_id = str(uuid4())
    _, conversations, _ = _overrides(document_id)
    conversations.get_latest_conversation_history.return_value = None
    try:
        response = client.get(f"/api/v1/documents/{document_id}/chat")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {"conversation_id": None, "messages": []}


def test_get_document_chat_hides_unowned_document() -> None:
    document_id = str(uuid4())
    document_repository, conversations, _ = _overrides(document_id)
    document_repository.get_owned_document.return_value = None
    try:
        response = client.get(f"/api/v1/documents/{document_id}/chat")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    conversations.get_latest_conversation_history.assert_not_called()


def test_chat_ask_hides_unowned_document() -> None:
    document_id = str(uuid4())
    repository, conversations, retrieval = _overrides(document_id)
    repository.get_owned_document.return_value = None
    try:
        response = client.post(
            "/api/v1/chat/ask",
            json={"document_id": document_id, "question": "What is the notice period?"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    retrieval.search.assert_not_called()
    conversations.persist_exchange.assert_not_called()


def test_chat_ask_creates_conversation_and_persists_exchange() -> None:
    document_id = str(uuid4())
    conversation_id = str(uuid4())
    assistant_message_id = str(uuid4())
    conversations = MagicMock(spec=ConversationRepository)
    conversations.persist_exchange.return_value = {
        "conversation_id": conversation_id,
        "user_message_id": str(uuid4()),
        "assistant_message_id": assistant_message_id,
    }
    chat_client = ReplyClient([_answer_reply()])
    document_repository, conversations, retrieval = _overrides(
        document_id,
        chat_client=chat_client,
        conversation_repository=conversations,
    )
    try:
        response = client.post(
            "/api/v1/chat/ask",
            json={
                "document_id": document_id,
                "question": "What is the notice period?",
                "retrieval_mode": "hybrid",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["conversation_id"] == conversation_id
    assert body["message_id"] == assistant_message_id
    assert body["insufficient_evidence"] is False
    assert body["citations"][0]["page_number"] == 4
    assert body["citations"][0]["section_title"] == "Termination"
    assert body["citations"][0]["quote"] == _retrieved_chunk().content
    search_request = retrieval.search.call_args.args[0]
    assert search_request.query == "What is the notice period?"
    assert search_request.top_k == 10
    conversations.persist_exchange.assert_called_once()
    persist_kwargs = conversations.persist_exchange.call_args.kwargs
    assert persist_kwargs["conversation_id"] is None
    assert persist_kwargs["question"] == "What is the notice period?"
    assert persist_kwargs["evidence"][0]["page_number"] == 4


def test_chat_follow_up_resolves_context_before_retrieval() -> None:
    document_id = str(uuid4())
    conversation_id = str(uuid4())
    conversations = MagicMock(spec=ConversationRepository)
    conversations.get_recent_messages.return_value = [
        {"role": "user", "content": "What is the notice period?"},
        {"role": "assistant", "content": "Thirty days [chunk-1]."},
    ]
    conversations.persist_exchange.return_value = {
        "conversation_id": conversation_id,
        "user_message_id": str(uuid4()),
        "assistant_message_id": str(uuid4()),
    }
    client_with_replies = ReplyClient(
        [
            json.dumps(
                {
                    "standalone_question":
                        "What happens if the tenant misses the notice period?"
                }
            ),
            json.dumps(
                {
                    "answer": "Missing the notice may result in early termination.",
                    "insufficient_evidence": False,
                    "citations": [
                        {
                            "chunk_id": "chunk-1",
                            "quote": "Failure to provide notice may result in early termination.",
                        }
                    ],
                }
            ),
        ]
    )
    retrieval_service = MagicMock()
    retrieval_service.search.return_value = [
        _retrieved_chunk(
            content="Failure to provide notice may result in early termination."
        )
    ]
    _, conversations, retrieval = _overrides(
        document_id,
        retrieval_service=retrieval_service,
        chat_client=client_with_replies,
        conversation_repository=conversations,
    )
    try:
        response = client.post(
            "/api/v1/chat/ask",
            json={
                "document_id": document_id,
                "conversation_id": conversation_id,
                "question": "What if I don't follow it?",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert retrieval.search.call_args.args[0].query == (
        "What happens if the tenant misses the notice period?"
    )
    assert "What if I don't follow it?" in client_with_replies.calls[1][1]["content"]
    assert "Thirty days [chunk-1]." in client_with_replies.calls[1][1]["content"]
    assert conversations.persist_exchange.call_args.kwargs["conversation_id"] == (
        conversation_id
    )


def test_chat_follow_up_answers_package_order_from_resolved_question() -> None:
    document_id = str(uuid4())
    conversation_id = str(uuid4())
    resolved_question = (
        "Which package categories are listed before Regular in the placement policy?"
    )
    package_text = (
        "Categories of Companies: Marquee: Salary package higher than 20 lakh per annum "
        "Super Dream: Salary package between 10 and 20 lakh per annum "
        "Dream: Salary package between 5 and 10 lakh per annum "
        "Regular: Salary package less than 5 lakh per annum"
    )
    conversations = MagicMock(spec=ConversationRepository)
    conversations.get_recent_messages.return_value = [
        {"role": "user", "content": "what is the lowest offers package name ?"},
        {"role": "assistant", "content": "Regular"},
    ]
    conversations.persist_exchange.return_value = {
        "conversation_id": conversation_id,
        "user_message_id": str(uuid4()),
        "assistant_message_id": str(uuid4()),
    }
    chat_client = ReplyClient(
        [
            json.dumps({"standalone_question": resolved_question}),
            json.dumps(
                {
                    "answer": (
                        "The categories listed before Regular are Marquee, "
                        "Super Dream, and Dream."
                    ),
                    "insufficient_evidence": False,
                    "citations": [
                        {
                            "chunk_id": "chunk-packages",
                            "quote": (
                                "Marquee: Salary package higher than 20 lakh per annum "
                                "Super Dream: Salary package between 10 and 20 lakh per "
                                "annum Dream: Salary package between 5 and 10 lakh per annum"
                            ),
                        }
                    ],
                }
            ),
        ]
    )
    retrieval_service = MagicMock()
    retrieval_service.search.return_value = [
        _retrieved_chunk(chunk_id="chunk-packages", content=package_text)
    ]
    _, conversations, retrieval = _overrides(
        document_id,
        retrieval_service=retrieval_service,
        chat_client=chat_client,
        conversation_repository=conversations,
    )
    try:
        response = client.post(
            "/api/v1/chat/ask",
            json={
                "document_id": document_id,
                "conversation_id": conversation_id,
                "question": "What are the other packages before it?",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["insufficient_evidence"] is False
    assert body["answer"] == (
        "The categories listed before Regular are Marquee, Super Dream, and Dream."
    )
    assert retrieval.search.call_args.args[0].query == resolved_question
    answer_payload = json.loads(chat_client.calls[1][1]["content"])
    assert answer_payload["question"] == "What are the other packages before it?"
    assert answer_payload["resolved_question"] == resolved_question


def test_chat_ask_rejects_conversation_for_another_document() -> None:
    document_id = str(uuid4())
    conversations = MagicMock(spec=ConversationRepository)
    conversations.get_recent_messages.return_value = None
    _, conversations, retrieval = _overrides(
        document_id, conversation_repository=conversations
    )
    try:
        response = client.post(
            "/api/v1/chat/ask",
            json={
                "document_id": document_id,
                "conversation_id": str(uuid4()),
                "question": "What is the notice period?",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    retrieval.search.assert_not_called()


def test_chat_ask_does_not_persist_when_model_fails() -> None:
    document_id = str(uuid4())
    conversations = MagicMock(spec=ConversationRepository)
    chat_client = ReplyClient([])
    chat_client.complete = MagicMock(
        side_effect=AnswerClientError("provider failed")
    )
    _, conversations, _ = _overrides(
        document_id,
        chat_client=chat_client,
        conversation_repository=conversations,
    )
    try:
        response = client.post(
            "/api/v1/chat/ask",
            json={"document_id": document_id, "question": "What is the notice period?"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    conversations.persist_exchange.assert_not_called()


def test_chat_ask_reports_unavailable_retrieval_embeddings() -> None:
    document_id = str(uuid4())
    conversations = MagicMock(spec=ConversationRepository)
    retrieval_service = MagicMock()
    retrieval_service.search.side_effect = EmbeddingModelMismatchError(
        "Stored embeddings do not match the configured model."
    )
    _, conversations, _ = _overrides(
        document_id,
        retrieval_service=retrieval_service,
        conversation_repository=conversations,
    )
    try:
        response = client.post(
            "/api/v1/chat/ask",
            json={"document_id": document_id, "question": "What is the notice period?"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert "Reprocess the document" in response.json()["detail"]
    conversations.persist_exchange.assert_not_called()

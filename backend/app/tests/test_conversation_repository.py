from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.repositories.conversation_repository import (
    ConversationNotFoundError,
    ConversationRepository,
)


class FakeResult:
    def __init__(
        self,
        *,
        scalar: Any = None,
        first: Any = None,
        rows: list[dict[str, Any]] | None = None,
    ) -> None:
        self.scalar = scalar
        self.first_value = first
        self.rows = rows or []

    def scalar_one(self) -> Any:
        return self.scalar

    def scalar_one_or_none(self) -> Any:
        return self.scalar

    def first(self) -> Any:
        return self.first_value

    def mappings(self) -> FakeResult:
        return self

    def all(self) -> list[dict[str, Any]]:
        return self.rows


class FakeSession:
    def __init__(self, results: list[FakeResult]) -> None:
        self.results = list(results)
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.enter_count = 0

    def __enter__(self) -> FakeSession:
        self.enter_count += 1
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, statement: Any, parameters: dict[str, Any]) -> FakeResult:
        self.calls.append((str(statement), parameters))
        return self.results.pop(0)


def test_persist_exchange_writes_both_messages_in_one_transaction() -> None:
    conversation_id = uuid4()
    user_message_id = uuid4()
    assistant_message_id = uuid4()
    session = FakeSession(
        [
            FakeResult(scalar=conversation_id),
            FakeResult(scalar=user_message_id),
            FakeResult(scalar=assistant_message_id),
            FakeResult(),
        ]
    )
    repository = ConversationRepository(lambda: session)
    evidence = [
        {
            "chunk_id": "chunk-1",
            "page_number": 2,
            "section_title": "Terms",
            "quote": "The notice period is 30 days.",
        }
    ]

    result = repository.persist_exchange(
        conversation_id=None,
        document_id=str(uuid4()),
        user_id=str(uuid4()),
        question="What is the notice period?",
        answer="The notice period is 30 days.",
        evidence=evidence,
    )

    assert result == {
        "conversation_id": str(conversation_id),
        "user_message_id": str(user_message_id),
        "assistant_message_id": str(assistant_message_id),
    }
    assert session.enter_count == 1
    assert len(session.calls) == 4
    assert "INSERT INTO public.conversations" in session.calls[0][0]
    assert "INSERT INTO public.messages" in session.calls[1][0]
    assert session.calls[1][1]["content"] == "What is the notice period?"
    assert "INSERT INTO public.messages" in session.calls[2][0]
    assert session.calls[2][1]["evidence"].find("chunk-1") >= 0


def test_existing_conversation_is_owner_and_document_scoped_before_saving() -> None:
    session = FakeSession([FakeResult(scalar=None)])
    repository = ConversationRepository(lambda: session)

    with pytest.raises(ConversationNotFoundError):
        repository.persist_exchange(
            conversation_id=str(uuid4()),
            document_id=str(uuid4()),
            user_id=str(uuid4()),
            question="Question",
            answer="Answer",
            evidence=[],
        )

    assert len(session.calls) == 1
    query, parameters = session.calls[0]
    assert "FOR UPDATE" in query
    assert {"conversation_id", "document_id", "user_id"} <= parameters.keys()


def test_recent_messages_are_returned_oldest_first() -> None:
    session = FakeSession(
        [
            FakeResult(first={"id": str(uuid4())}),
            FakeResult(
                rows=[
                    {"role": "assistant", "content": "Second"},
                    {"role": "user", "content": "First"},
                ]
            ),
        ]
    )
    repository = ConversationRepository(lambda: session)

    history = repository.get_recent_messages(
        str(uuid4()), str(uuid4()), str(uuid4()), limit=10
    )

    assert history == [
        {"role": "user", "content": "First"},
        {"role": "assistant", "content": "Second"},
    ]


def test_recent_messages_returns_none_for_unowned_conversation() -> None:
    session = FakeSession([FakeResult(first=None)])
    repository = ConversationRepository(lambda: session)

    history = repository.get_recent_messages(
        str(uuid4()), str(uuid4()), str(uuid4()), limit=10
    )

    assert history is None
    assert len(session.calls) == 1


def test_latest_conversation_history_returns_messages_in_source_order() -> None:
    conversation_id = uuid4()
    session = FakeSession(
        [
            FakeResult(first={"id": conversation_id}),
            FakeResult(
                rows=[
                    {
                        "id": uuid4(),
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
                    },
                    {
                        "id": uuid4(),
                        "role": "user",
                        "content": "What is the notice period?",
                        "evidence": [],
                        "created_at": "2026-12-22T10:00:00Z",
                    },
                ]
            ),
        ]
    )
    repository = ConversationRepository(lambda: session)

    history = repository.get_latest_conversation_history(
        str(uuid4()), str(uuid4())
    )

    assert history is not None
    assert history["conversation_id"] == str(conversation_id)
    assert [message["role"] for message in history["messages"]] == [
        "user",
        "assistant",
    ]
    assert history["messages"][1]["evidence"][0]["chunk_id"] == "chunk-1"
    assert len(session.calls) == 2
    assert "ORDER BY updated_at DESC" in session.calls[0][0]
    assert session.calls[1][1]["limit"] == 100


def test_latest_conversation_history_returns_none_when_no_conversation_exists() -> None:
    session = FakeSession([FakeResult(first=None)])
    repository = ConversationRepository(lambda: session)

    assert repository.get_latest_conversation_history(
        str(uuid4()), str(uuid4())
    ) is None
    assert len(session.calls) == 1

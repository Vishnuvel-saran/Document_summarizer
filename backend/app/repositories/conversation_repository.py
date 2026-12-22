from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy import text

from app import db as db_module


class ConversationNotFoundError(LookupError):
    pass


class ConversationRepository:
    def __init__(
        self,
        session_factory: Callable[[], AbstractContextManager[Any]] | None = None,
    ) -> None:
        self._session_factory = session_factory or db_module.db_session

    def get_recent_messages(
        self,
        conversation_id: str,
        user_id: str,
        document_id: str,
        limit: int,
    ) -> list[dict[str, Any]] | None:
        if limit <= 0:
            raise ValueError("Message history limit must be positive.")
        with self._session_factory() as connection:
            conversation = connection.execute(
                text(
                    """
                    SELECT id
                    FROM public.conversations
                    WHERE id = :conversation_id
                      AND user_id = :user_id
                      AND document_id = :document_id
                    """
                ),
                {
                    "conversation_id": conversation_id,
                    "user_id": user_id,
                    "document_id": document_id,
                },
            ).first()
            if conversation is None:
                return None

            rows = (
                connection.execute(
                    text(
                        """
                        SELECT role, content
                        FROM public.messages
                        WHERE conversation_id = :conversation_id
                        ORDER BY created_at DESC,
                                 CASE role WHEN 'assistant' THEN 0 ELSE 1 END,
                                 id DESC
                        LIMIT :limit
                        """
                    ),
                    {"conversation_id": conversation_id, "limit": limit},
                )
                .mappings()
                .all()
            )
            return [dict(row) for row in reversed(rows)]

    def get_latest_conversation_history(
        self, document_id: str, user_id: str, limit: int = 100
    ) -> dict[str, Any] | None:
        if limit <= 0:
            raise ValueError("Conversation history limit must be positive.")
        with self._session_factory() as connection:
            conversation = (
                connection.execute(
                    text(
                        """
                        SELECT id
                        FROM public.conversations
                        WHERE document_id = :document_id AND user_id = :user_id
                        ORDER BY updated_at DESC, created_at DESC, id DESC
                        LIMIT 1
                        """
                    ),
                    {"document_id": document_id, "user_id": user_id},
                )
                .mappings()
                .first()
            )
            if conversation is None:
                return None

            conversation_id = str(conversation["id"])
            rows = (
                connection.execute(
                    text(
                        """
                        SELECT id, role, content, evidence, created_at
                        FROM public.messages
                        WHERE conversation_id = :conversation_id
                        ORDER BY created_at DESC, id DESC
                        LIMIT :limit
                        """
                    ),
                    {"conversation_id": conversation_id, "limit": limit},
                )
                .mappings()
                .all()
            )
            messages = [dict(row) for row in reversed(rows)]
            for message in messages:
                message["id"] = str(message["id"])
                evidence = message.get("evidence") or []
                message["evidence"] = (
                    json.loads(evidence) if isinstance(evidence, str) else evidence
                )
            return {"conversation_id": conversation_id, "messages": messages}

    def persist_exchange(
        self,
        *,
        conversation_id: str | None,
        document_id: str,
        user_id: str,
        question: str,
        answer: str,
        evidence: list[dict[str, Any]],
    ) -> dict[str, str]:
        with self._session_factory() as connection:
            if conversation_id is None:
                conversation_id = str(
                    connection.execute(
                        text(
                            """
                            INSERT INTO public.conversations (user_id, document_id, title)
                            VALUES (:user_id, :document_id, :title)
                            RETURNING id
                            """
                        ),
                        {
                            "user_id": user_id,
                            "document_id": document_id,
                            "title": question[:120],
                        },
                    ).scalar_one()
                )
            else:
                owned_conversation = connection.execute(
                    text(
                        """
                        SELECT id
                        FROM public.conversations
                        WHERE id = :conversation_id
                          AND user_id = :user_id
                          AND document_id = :document_id
                        FOR UPDATE
                        """
                    ),
                    {
                        "conversation_id": conversation_id,
                        "user_id": user_id,
                        "document_id": document_id,
                    },
                ).scalar_one_or_none()
                if owned_conversation is None:
                    raise ConversationNotFoundError("Conversation not found.")

            user_message_id = str(
                connection.execute(
                    text(
                        """
                        INSERT INTO public.messages (conversation_id, role, content)
                        VALUES (:conversation_id, 'user', :content)
                        RETURNING id
                        """
                    ),
                    {"conversation_id": conversation_id, "content": question},
                ).scalar_one()
            )
            assistant_message_id = str(
                connection.execute(
                    text(
                        """
                        INSERT INTO public.messages (conversation_id, role, content, evidence)
                        VALUES (:conversation_id, 'assistant', :content, CAST(:evidence AS jsonb))
                        RETURNING id
                        """
                    ),
                    {
                        "conversation_id": conversation_id,
                        "content": answer,
                        "evidence": json.dumps(evidence, ensure_ascii=False),
                    },
                ).scalar_one()
            )
            connection.execute(
                text(
                    """
                    UPDATE public.conversations
                    SET updated_at = NOW()
                    WHERE id = :conversation_id
                      AND user_id = :user_id
                      AND document_id = :document_id
                    """
                ),
                {
                    "conversation_id": conversation_id,
                    "user_id": user_id,
                    "document_id": document_id,
                },
            )

        return {
            "conversation_id": conversation_id,
            "user_message_id": user_message_id,
            "assistant_message_id": assistant_message_id,
        }

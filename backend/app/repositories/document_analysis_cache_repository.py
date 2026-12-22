from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, Literal

from sqlalchemy import text

from app import db as db_module


AnalysisType = Literal["summary", "extraction"]


class DocumentAnalysisCacheRepository:
    def __init__(
        self,
        session_factory: Callable[[], AbstractContextManager[Any]] | None = None,
    ) -> None:
        self._session_factory = session_factory or db_module.db_session

    def get_cached_response(
        self,
        *,
        document_id: str,
        user_id: str,
        analysis_type: AnalysisType,
        analysis_key: str,
        processing_fingerprint: str,
    ) -> dict[str, Any] | None:
        with self._session_factory() as connection:
            row = (
                connection.execute(
                    text(
                        """
                        SELECT cache.response
                        FROM public.document_analysis_cache AS cache
                        JOIN public.documents AS document
                          ON document.id = cache.document_id
                        WHERE cache.document_id = :document_id
                          AND document.user_id = :user_id
                          AND cache.analysis_type = :analysis_type
                          AND cache.analysis_key = :analysis_key
                          AND cache.processing_fingerprint = :processing_fingerprint
                        """
                    ),
                    {
                        "document_id": document_id,
                        "user_id": user_id,
                        "analysis_type": analysis_type,
                        "analysis_key": analysis_key,
                        "processing_fingerprint": processing_fingerprint,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        response = row["response"]
        if isinstance(response, str):
            response = json.loads(response)
        if not isinstance(response, dict):
            raise ValueError("Cached document analysis response is malformed.")
        return response

    def save_response(
        self,
        *,
        document_id: str,
        user_id: str,
        analysis_type: AnalysisType,
        analysis_key: str,
        processing_fingerprint: str,
        response: dict[str, Any],
    ) -> None:
        with self._session_factory() as connection:
            saved = connection.execute(
                text(
                    """
                    INSERT INTO public.document_analysis_cache (
                        document_id, analysis_type, analysis_key,
                        processing_fingerprint, response, updated_at
                    )
                    SELECT document.id, :analysis_type, :analysis_key,
                           document.processing_fingerprint,
                           CAST(:response AS jsonb), NOW()
                    FROM public.documents AS document
                    WHERE document.id = :document_id
                      AND document.user_id = :user_id
                      AND document.status = 'ready'
                      AND document.processing_fingerprint = :processing_fingerprint
                    ON CONFLICT (document_id, analysis_type, analysis_key)
                    DO UPDATE SET
                        processing_fingerprint = EXCLUDED.processing_fingerprint,
                        response = EXCLUDED.response,
                        updated_at = NOW()
                    RETURNING document_id
                    """
                ),
                {
                    "document_id": document_id,
                    "user_id": user_id,
                    "analysis_type": analysis_type,
                    "analysis_key": analysis_key,
                    "processing_fingerprint": processing_fingerprint,
                    "response": json.dumps(response, ensure_ascii=False),
                },
            ).first()
            if saved is None:
                raise RuntimeError(
                    "Document changed before the analysis result could be cached."
                )

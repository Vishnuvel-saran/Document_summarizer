from __future__ import annotations

import json

import pytest

from app.services.extraction import (
    ClauseExtractionService,
    EvidenceValidationError,
    ExtractionError,
)


class FakeClient:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls: list[list[dict[str, str]]] = []
        self.call_options: list[dict[str, object]] = []

    def complete(self, messages: list[dict[str, str]], **kwargs: object) -> str:
        self.calls.append(messages)
        self.call_options.append(kwargs)
        return self.replies.pop(0)


def _chunk(
    chunk_id: str = "c1",
    content: str = "The tenant shall provide thirty days' written notice before terminating the agreement.",
    page_number: int | None = 4,
) -> dict[str, object]:
    return {
        "id": chunk_id,
        "document_id": "doc-1",
        "content": content,
        "page_number": page_number,
    }


def _finding(
    *,
    category: str = "termination",
    title: str = "Termination notice period",
    clause_text: str = "The tenant shall provide thirty days' written notice before terminating the agreement.",
    explanation: str = "The tenant must give written notice at least thirty days before termination.",
    chunk_id: str = "c1",
) -> dict[str, str]:
    return {
        "category": category,
        "title": title,
        "clause_text": clause_text,
        "explanation": explanation,
        "chunk_id": chunk_id,
    }


def test_extract_returns_exact_evidence_and_database_page_metadata() -> None:
    reply = json.dumps(
        {
            "findings": [
                {
                    **_finding(),
                    "importance": "low",
                    "page_number": 999,
                }
            ]
        }
    )
    client = FakeClient([reply])

    result = ClauseExtractionService(client).extract(
        document_id="doc-1",
        chunks=[_chunk()],
    )

    assert result.clauses[0].clause_text == _chunk()["content"]
    assert result.clauses[0].page_number == 4
    assert result.clauses[0].importance == "medium"
    assert client.calls[0][0]["role"] == "system"
    assert "legal advice" in client.calls[0][0]["content"]
    assert client.call_options == [
        {"max_tokens": 4096, "reasoning_effort": "none", "json_mode": True}
    ]


def test_extract_empty_document_returns_empty_without_calling_model() -> None:
    client = FakeClient([])

    result = ClauseExtractionService(client).extract(document_id="doc-1", chunks=[])

    assert result.clauses == []
    assert client.calls == []


def test_extract_no_relevant_clauses_returns_empty_list() -> None:
    result = ClauseExtractionService(FakeClient(['{"findings": []}'])).extract(
        document_id="doc-1",
        chunks=[_chunk(content="This document contains ordinary descriptive text.")],
    )

    assert result.clauses == []


def test_extract_accepts_json_wrapped_in_fence_and_prose() -> None:
    client = FakeClient(
        ['Here is the result:\n```json\n{"findings": []}\n```']
    )

    result = ClauseExtractionService(client).extract(
        document_id="doc-1",
        chunks=[_chunk()],
    )

    assert result.clauses == []
    assert len(client.calls) == 1


def test_extract_groups_long_documents_within_input_budget() -> None:
    client = FakeClient(['{"findings": []}', '{"findings": []}', '{"findings": []}'])
    service = ClauseExtractionService(client, max_input_chars=10)

    result = service.extract(
        document_id="doc-1",
        chunks=[_chunk(content="A" * 25)],
    )

    assert result.clauses == []
    assert len(client.calls) == 3
    assert all(len(call[1]["content"]) > 0 for call in client.calls)


@pytest.mark.parametrize("reply", ["not json", "{}"])
def test_extract_rejects_invalid_model_output(reply: str) -> None:
    service = ClauseExtractionService(FakeClient([reply, reply]))

    with pytest.raises(ExtractionError, match="malformed structured output"):
        service.extract(document_id="doc-1", chunks=[_chunk()])


def test_extract_retries_malformed_structured_output_once() -> None:
    client = FakeClient(["not valid JSON", '{"findings": []}'])

    result = ClauseExtractionService(client).extract(
        document_id="doc-1",
        chunks=[_chunk()],
    )

    assert result.clauses == []
    assert len(client.calls) == 2
    assert "top-level \"findings\" array" in client.calls[1][0]["content"]


def test_extract_retries_once_when_model_quote_is_not_exact() -> None:
    invalid = _finding(clause_text="The tenant needs to give a month's notice.")
    valid = _finding()
    client = FakeClient(
        [
            json.dumps({"findings": [invalid]}),
            json.dumps({"findings": [valid]}),
        ]
    )

    result = ClauseExtractionService(client).extract(
        document_id="doc-1",
        chunks=[_chunk()],
    )

    assert result.clauses[0].clause_text == _chunk()["content"]
    assert len(client.calls) == 2
    assert "Copy clause_text as an exact, contiguous substring" in client.calls[1][0]["content"]


@pytest.mark.parametrize(
    ("finding", "message"),
    [
        (_finding(chunk_id="invented"), "unknown or unauthorized"),
        (_finding(clause_text="An invented clause."), "not present"),
    ],
)
def test_extract_rejects_fabricated_evidence(
    finding: dict[str, str], message: str
) -> None:
    service = ClauseExtractionService(
        FakeClient(
            [
                json.dumps({"findings": [finding]}),
                json.dumps({"findings": [finding]}),
            ]
        )
    )

    with pytest.raises(EvidenceValidationError, match=message):
        service.extract(document_id="doc-1", chunks=[_chunk()])


def test_extract_preserves_distinct_conditions_from_same_chunk() -> None:
    source = "Payment is due on the first day. Late payment incurs a penalty."
    findings = [
        _finding(
            category="payment",
            title="Payment due date",
            clause_text="Payment is due on the first day.",
            explanation="Payment is due on the first day.",
        ),
        _finding(
            category="penalty",
            title="Late payment penalty",
            clause_text="Late payment incurs a penalty.",
            explanation="A penalty applies to late payment.",
        ),
    ]
    result = ClauseExtractionService(
        FakeClient([json.dumps({"findings": findings})])
    ).extract(
        document_id="doc-1",
        chunks=[_chunk(content=source)],
    )

    assert len(result.clauses) == 2
    assert [clause.importance for clause in result.clauses] == ["medium", "high"]


def test_extract_deduplicates_repeated_identical_findings() -> None:
    finding = _finding()
    result = ClauseExtractionService(
        FakeClient([json.dumps({"findings": [finding, finding]})])
    ).extract(
        document_id="doc-1",
        chunks=[_chunk()],
    )

    assert len(result.clauses) == 1

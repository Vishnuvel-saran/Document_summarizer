from __future__ import annotations

import json

from app.schemas.retrieval import RetrievalResult
from app.services.answer.client import AnswerClientError
from app.services.qa import ABSTENTION_ANSWER, ConversationQAService


class FakeClient:
    def __init__(
        self, replies: list[str] | None = None, *, fail: bool = False
    ) -> None:
        self.replies = list(replies or [])
        self.fail = fail
        self.calls: list[list[dict[str, str]]] = []
        self.call_options: list[dict[str, object]] = []

    def complete(
        self, messages: list[dict[str, str]], **kwargs: object
    ) -> str:
        self.calls.append(messages)
        self.call_options.append(kwargs)
        if self.fail:
            raise AnswerClientError("Provider unavailable.")
        return self.replies.pop(0)


def _chunk(
    chunk_id: str = "chunk-1",
    content: str = "The tenant must give thirty days' written notice.",
    page_number: int | None = 4,
    section_title: str | None = "Termination",
) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        content=content,
        page_number=page_number,
        page_start=page_number,
        page_end=page_number,
        section_title=section_title,
        block_type="paragraph",
        source_block_indices=[0],
        source_metadata={},
        rank=1,
        retrieval_mode="hybrid",
    )


def _answer(
    *,
    chunk_id: str = "chunk-1",
    quote: str = "The tenant must give thirty days' written notice.",
    insufficient_evidence: bool = False,
) -> str:
    return json.dumps(
        {
            "answer": "The tenant must give 30 days' written notice.",
            "insufficient_evidence": insufficient_evidence,
            "citations": [{"chunk_id": chunk_id, "quote": quote}],
        }
    )


def test_answer_returns_validated_citation_with_stored_metadata() -> None:
    client = FakeClient([_answer()])
    service = ConversationQAService(client)

    result = service.answer(
        question="What is the notice period?",
        history=[],
        chunks=[_chunk()],
    )

    assert result.answer == "The tenant must give 30 days' written notice."
    assert result.insufficient_evidence is False
    assert result.citations[0].chunk_id == "chunk-1"
    assert result.citations[0].quote == _chunk().content
    assert result.citations[0].page_number == 4
    assert client.call_options[0]["json_mode"] is True
    assert result.citations[0].section_title == "Termination"


def test_answer_can_compare_explicit_package_ranges_from_evidence() -> None:
    content = (
        "Categories of Companies: Marquee: Salary package higher than 20 lakh per annum "
        "Super Dream: Salary package between 10 and 20 lakh per annum "
        "Dream: Salary package between 5 and 10 lakh per annum "
        "Regular: Salary package less than 5 lakh per annum"
    )
    quote = "Super Dream: Salary package between 10 and 20 lakh per annum"
    answer = "Super Dream is the second-highest category at 10 to 20 lakh per annum."
    valid_response = {
        "answer": answer,
        "insufficient_evidence": False,
        "citations": [{"chunk_id": "chunk-1", "quote": quote}],
    }
    client = FakeClient(
        [
            json.dumps(
                {
                    **valid_response,
                    "citations": [
                        {
                            "chunk_id": "chunk-1",
                            "quote": "Super Dream: Salary package is 10 to 20 LPA",
                        }
                    ],
                }
            ),
            json.dumps(valid_response),
        ]
    )

    result = ConversationQAService(client).answer(
        question="What is the second highest package called and its range of lpa?",
        resolved_question=(
            "Which package category is second-highest, and what salary range does "
            "the document state for it?"
        ),
        history=[],
        chunks=[_chunk(content=content, page_number=1, section_title="Placement Policy")],
    )

    assert result.answer == answer
    assert result.insufficient_evidence is False
    assert result.citations[0].quote == quote
    assert result.citations[0].page_number == 1
    assert "ranking stated salary ranges" in client.calls[0][0]["content"]
    assert len(client.calls) == 2
    assert "copied verbatim as a substring" in client.calls[1][0]["content"]


def test_answer_can_identify_third_highest_package_range() -> None:
    content = (
        "Categories of Companies: Marquee: Salary package higher than 20 lakh per annum "
        "Super Dream: Salary package between 10 and 20 lakh per annum "
        "Dream: Salary package between 5 and 10 lakh per annum "
        "Regular: Salary package less than 5 lakh per annum"
    )
    quote = "Dream: Salary package between 5 and 10 lakh per annum"
    answer = "Dream is the third-highest category at 5 to 10 lakh per annum."
    client = FakeClient(
        [
            json.dumps(
                {
                    "answer": answer,
                    "insufficient_evidence": False,
                    "citations": [{"chunk_id": "chunk-1", "quote": quote}],
                }
            )
        ]
    )

    result = ConversationQAService(client).answer(
        question="What is the third highest package called and its range of lpa?",
        resolved_question=(
            "Which package category is third-highest, and what salary range does "
            "the document state for it?"
        ),
        history=[],
        chunks=[_chunk(content=content, page_number=1, section_title="Placement Policy")],
    )

    assert result.answer == answer
    assert result.insufficient_evidence is False
    assert result.citations[0].quote == quote
    assert result.citations[0].page_number == 1


def test_follow_up_resolution_uses_history_but_answer_keeps_original_question() -> None:
    client = FakeClient(
        [
            json.dumps(
                {"standalone_question": "What happens if the tenant misses the notice period?"}
            ),
            _answer(),
        ]
    )
    service = ConversationQAService(client)
    history = [
        {"role": "user", "content": "What is the notice period?"},
        {"role": "assistant", "content": "Thirty days [chunk-1]."},
    ]

    resolved = service.resolve_question("What if I don't follow it?", history)
    result = service.answer(
        question="What if I don't follow it?",
        resolved_question=resolved,
        history=history,
        chunks=[_chunk()],
    )

    assert resolved == "What happens if the tenant misses the notice period?"
    assert "What if I don't follow it?" in client.calls[1][1]["content"]
    assert "Thirty days [chunk-1]." in client.calls[1][1]["content"]
    answer_payload = json.loads(client.calls[1][1]["content"])
    assert answer_payload["resolved_question"] == resolved
    assert result.citations[0].chunk_id == "chunk-1"


def test_question_without_history_does_not_call_resolver() -> None:
    client = FakeClient([_answer()])
    service = ConversationQAService(client)

    assert service.resolve_question("What is the notice period?", []) == (
        "What is the notice period?"
    )
    assert len(client.calls) == 0


def test_empty_evidence_abstains_without_calling_model() -> None:
    client = FakeClient()
    result = ConversationQAService(client).answer(
        question="What is the CEO's phone number?",
        history=[],
        chunks=[],
    )

    assert result.answer == ABSTENTION_ANSWER
    assert result.insufficient_evidence is True
    assert result.citations == []
    assert client.calls == []


def test_invalid_citation_falls_back_to_insufficient_evidence() -> None:
    client = FakeClient(
        [
            _answer(quote="A made-up quotation."),
            _answer(quote="Still a made-up quotation."),
        ]
    )

    result = ConversationQAService(client).answer(
        question="What is the notice period?",
        history=[],
        chunks=[_chunk()],
    )

    assert result.answer == ABSTENTION_ANSWER
    assert result.insufficient_evidence is True
    assert result.citations == []
    assert len(client.calls) == 2


def test_model_abstention_is_returned_as_insufficient_evidence() -> None:
    client = FakeClient(
        [
            json.dumps(
                {
                    "answer": ABSTENTION_ANSWER,
                    "insufficient_evidence": True,
                    "citations": [],
                }
            )
        ]
    )

    result = ConversationQAService(client).answer(
        question="What is the CEO's phone number?",
        history=[],
        chunks=[_chunk()],
    )

    assert result.answer == ABSTENTION_ANSWER
    assert result.insufficient_evidence is True
    assert result.citations == []


def test_model_output_is_retried_once_when_structured_output_is_invalid() -> None:
    client = FakeClient(["not JSON", _answer()])

    result = ConversationQAService(client).answer(
        question="What is the notice period?",
        history=[],
        chunks=[_chunk()],
    )

    assert result.insufficient_evidence is False
    assert len(client.calls) == 2

"""OpenRouter LLM client for answer generation.

Uses the openai Python SDK pointed at the OpenRouter base URL so we can reuse
the same integration pattern as the embedding client.  A separate API key
(ANSWER_API_KEY) is used so usage can be tracked and rotated independently.
"""

from __future__ import annotations

import logging
from typing import Any

from openai import OpenAI


logger = logging.getLogger("document_intelligence_api")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class AnswerClientError(RuntimeError):
    """Sanitised failure from the answer-generation provider."""


class OpenRouterAnswerClient:
    """Thin wrapper around the OpenAI-compatible OpenRouter chat endpoint."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "nvidia/nemotron-3.5-super-vl:free",
        max_tokens: int = 1024,
        temperature: float = 0.2,
        timeout_seconds: float = 60.0,
        max_retries: int = 2,
        # Injected in tests to avoid real HTTP calls.
        _client: OpenAI | None = None,
    ) -> None:
        if not api_key and _client is None:
            raise ValueError("ANSWER_API_KEY is required for answer generation.")
        if max_tokens <= 0:
            raise ValueError("max_tokens must be positive.")

        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature

        self._client = _client or OpenAI(
            api_key=api_key,
            base_url=OPENROUTER_BASE_URL,
            timeout=timeout_seconds,
            max_retries=max_retries,
        )

    def complete(
        self,
        messages: list[dict],
        *,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        json_mode: bool = False,
    ) -> str:
        """Send a list of chat messages and return the assistant reply text."""
        if not messages:
            raise ValueError("messages must not be empty.")
        if max_tokens is not None and max_tokens <= 0:
            raise ValueError("max_tokens must be positive.")
        request_options: dict[str, Any] = {
            "model": self.model,
            "messages": messages,  # type: ignore[arg-type]
            "max_tokens": max_tokens if max_tokens is not None else self.max_tokens,
            "temperature": self.temperature,
        }
        if reasoning_effort is not None:
            request_options["extra_body"] = {"reasoning": {"effort": reasoning_effort}}
        if json_mode:
            request_options["response_format"] = {"type": "json_object"}
        try:
            response = self._client.chat.completions.create(
                **request_options,
            )
        except Exception as exc:
            logger.warning("OpenRouter answer request failed: %s", type(exc).__name__)
            raise AnswerClientError(
                "The answer provider request failed."
            ) from exc

        choice = response.choices[0] if response.choices else None
        if choice is None or choice.message is None or choice.message.content is None:
            message = getattr(choice, "message", None) if choice is not None else None
            message_extra = getattr(message, "model_extra", None) or {}
            response_extra = getattr(response, "model_extra", None) or {}
            tool_calls = getattr(message, "tool_calls", None) or []
            logger.warning(
                "OpenRouter answer response had no text: finish_reason=%s, "
                "refusal_present=%s, reasoning_present=%s, tool_calls=%d, "
                "message_extra_fields=%s, response_extra_fields=%s",
                getattr(choice, "finish_reason", None),
                bool(getattr(message, "refusal", None)),
                bool(getattr(message, "reasoning", None) or message_extra.get("reasoning")),
                len(tool_calls),
                sorted(message_extra.keys()),
                sorted(response_extra.keys()),
            )
            raise AnswerClientError("The answer provider returned an empty response.")

        content = choice.message.content
        if isinstance(content, list):
            text_parts: list[str] = []
            for part in content:
                if isinstance(part, dict):
                    if part.get("type") == "text" and isinstance(part.get("text"), str):
                        text_parts.append(part["text"])
                elif getattr(part, "type", None) == "text" and getattr(part, "text", None):
                    text_parts.append(str(part.text))
            content = "".join(text_parts)
        if not isinstance(content, str) or not content.strip():
            logger.warning("OpenRouter answer response contained unsupported or empty content")
            raise AnswerClientError("The answer provider returned an empty response.")

        return content.strip()


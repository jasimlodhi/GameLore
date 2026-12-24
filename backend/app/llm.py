"""Groq chat completions, streamed. Plain httpx against Groq's OpenAI-compatible API.

Groq streams Server-Sent Events: one `data: {json}` line per piece of the answer, then
`data: [DONE]`. Each JSON chunk carries a text delta in choices[0].delta.content; the last
one carries the finish reason and token usage (under `x_groq.usage`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import httpx

log = logging.getLogger(__name__)


class LLMError(Exception):
    """Any failure talking to the LLM, with a message that is safe to show to users."""

    def __init__(
        self, message: str, *, status: int | None = None, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


@dataclass
class ChatChunk:
    """One streamed piece: some text, or (at the end) the finish reason and token usage."""

    text: str = ""
    finish_reason: str | None = None
    usage: dict[str, int] = field(default_factory=dict)


class GroqClient:
    def __init__(
        self,
        api_key: str,
        *,
        model: str,
        base_url: str = "https://api.groq.com/openai/v1",
        reasoning_effort: str = "low",
        max_tokens: int = 1024,
        transport: httpx.AsyncBaseTransport | None = None,  # tests pass a MockTransport
    ) -> None:
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.max_tokens = max_tokens
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"},
            # Generous read timeout: the gap before the first token includes hidden reasoning.
            timeout=httpx.Timeout(60.0, connect=10.0),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[ChatChunk]:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": 0.2,  # factual Q&A: little creativity wanted
            "max_completion_tokens": self.max_tokens,
            "reasoning_effort": self.reasoning_effort,
            "include_reasoning": False,  # never send the model's thinking to the user
        }
        try:
            async with self._client.stream("POST", self._url, json=body) as response:
                if response.status_code != 200:
                    await response.aread()
                    raise _http_error(response)
                async for line in response.aiter_lines():
                    chunk = _parse_line(line)
                    if chunk is _DONE:
                        return
                    if chunk is not None:
                        yield chunk
        except httpx.TimeoutException as exc:
            raise LLMError("The language model took too long to respond.") from exc
        except httpx.TransportError as exc:
            raise LLMError("Could not reach the language model service.") from exc


_DONE = ChatChunk()  # sentinel for `data: [DONE]`


def _parse_line(line: str) -> ChatChunk | None:
    """Turn one SSE line into a ChatChunk; None for blank lines, comments and empty deltas."""
    if not line.startswith("data:"):
        return None  # blank separator lines and ": keep-alive" comments
    payload = line[len("data:") :].strip()
    if payload == "[DONE]":
        return _DONE
    data = json.loads(payload)
    if "error" in data:  # an error can also arrive mid-stream
        raise LLMError(f"Language model error: {data['error'].get('message', 'unknown')}")
    choice = (data.get("choices") or [{}])[0]
    text = (choice.get("delta") or {}).get("content") or ""
    finish = choice.get("finish_reason")
    usage = (data.get("x_groq") or {}).get("usage") or data.get("usage") or {}
    if not text and not finish and not usage:
        return None
    usage = {k: v for k, v in usage.items() if k.endswith("_tokens") and isinstance(v, int)}
    return ChatChunk(text=text, finish_reason=finish, usage=usage)


def _http_error(response: httpx.Response) -> LLMError:
    try:
        detail = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = response.text[:200]
    status = response.status_code
    log.warning("Groq returned %s: %s", status, detail)
    if status == 429:
        retry_after = _retry_after_seconds(response.headers.get("retry-after"))
        wait = f" Try again in {retry_after:.0f} s." if retry_after else " Try again shortly."
        return LLMError(
            "The language model is rate limited." + wait, status=429, retry_after=retry_after
        )
    if status in (401, 403):
        # Our configuration problem, not the user's: keep the detail in the server log only.
        return LLMError("The language model rejected the API key.", status=status)
    return LLMError(f"The language model returned an error ({status}).", status=status)


def _retry_after_seconds(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None

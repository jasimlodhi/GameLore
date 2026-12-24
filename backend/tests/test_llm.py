"""GroqClient against a fake Groq (httpx.MockTransport): no network, no API key."""

import asyncio
import json

import httpx
import pytest

from app.llm import ChatChunk, GroqClient, LLMError


def sse_body(*payloads: dict | str) -> bytes:
    """Build a Groq-style SSE stream: `data: {json}` lines, blank lines between, then [DONE]."""
    lines = [f"data: {p if isinstance(p, str) else json.dumps(p)}\n\n" for p in payloads]
    return ("".join(lines) + "data: [DONE]\n\n").encode()


def delta(text: str) -> dict:
    return {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]}


FINAL = {
    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    "x_groq": {
        "id": "req_1",
        "usage": {
            "prompt_tokens": 50,
            "completion_tokens": 7,
            "total_tokens": 57,
            "queue_time": 0.1,
        },
    },
}


def make_client(handler) -> GroqClient:
    return GroqClient("test-key", model="test-model", transport=httpx.MockTransport(handler))


def collect(client: GroqClient) -> list[ChatChunk]:
    async def run() -> list[ChatChunk]:
        try:
            return [c async for c in client.stream_chat([{"role": "user", "content": "hi"}])]
        finally:
            await client.aclose()

    return asyncio.run(run())


def test_streams_text_then_finish_and_usage() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        body = sse_body(
            {"choices": [{"delta": {"role": "assistant", "content": ""}}]},
            delta("Hello"),
            delta(" there"),
            FINAL,
        )
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    chunks = collect(make_client(handler))

    assert "".join(c.text for c in chunks) == "Hello there"
    assert chunks[-1].finish_reason == "stop"
    # Only *_tokens counts are kept (queue_time etc. dropped).
    assert chunks[-1].usage == {"prompt_tokens": 50, "completion_tokens": 7, "total_tokens": 57}
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["stream"] is True
    assert seen["body"]["model"] == "test-model"
    assert seen["body"]["include_reasoning"] is False


def test_rate_limit_becomes_llm_error_with_retry_after() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"retry-after": "3"},
            json={"error": {"message": "Rate limit reached for tokens"}},
        )

    with pytest.raises(LLMError) as info:
        collect(make_client(handler))

    assert info.value.status == 429
    assert info.value.retry_after == 3.0
    assert "Try again in 3 s" in str(info.value)


def test_bad_key_error_hides_provider_detail() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Invalid API Key gsk_secret"}})

    with pytest.raises(LLMError) as info:
        collect(make_client(handler))

    assert info.value.status == 401
    assert "gsk_" not in str(info.value)


def test_error_inside_the_stream_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = sse_body(delta("Half an "), {"error": {"message": "upstream overloaded"}})
        return httpx.Response(200, content=body)

    with pytest.raises(LLMError, match="upstream overloaded"):
        collect(make_client(handler))


def test_network_failure_becomes_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("name resolution failed")

    with pytest.raises(LLMError, match="Could not reach"):
        collect(make_client(handler))

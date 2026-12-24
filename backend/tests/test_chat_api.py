"""POST /api/chat end to end, with a fake retriever and a fake Groq (no DB, no network)."""

import json

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.llm import GroqClient
from app.main import app
from app.retrieval import RetrievedChunk
from app.services import get_llm, get_retriever

from .test_llm import FINAL, delta, sse_body

CHUNK = RetrievedChunk(
    chunk_id=1,
    page_id=10,
    title="Moonveil",
    url="https://eldenring.wiki.gg/wiki/Moonveil",
    section="Introduction",
    content="Moonveil > Introduction\nA katana with a glintstone blade.",
    similarity=0.71,
)


class FakeRetriever:
    def __init__(self, chunks=None, error: Exception | None = None) -> None:
        self.chunks = [CHUNK] if chunks is None else chunks
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def search(self, question: str, k: int) -> list[RetrievedChunk]:
        self.calls.append((question, k))
        if self.error:
            raise self.error
        return self.chunks


def fake_groq(handler) -> GroqClient:
    return GroqClient("test-key", model="test-model", transport=httpx.MockTransport(handler))


def answering(*texts: str):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body(*(delta(t) for t in texts), FINAL))

    return handler


def parse_sse(text: str) -> list[tuple[str, object]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def use(retriever=None, llm=None, settings: Settings | None = None) -> None:
    if retriever is not None:
        app.dependency_overrides[get_retriever] = lambda: retriever
    if llm is not None:
        app.dependency_overrides[get_llm] = lambda: llm
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings


def test_chat_streams_sources_tokens_and_done(client: TestClient) -> None:
    retriever = FakeRetriever()
    use(retriever, fake_groq(answering("Moonveil is a ", "katana \u30101\u3011.")))

    response = client.post("/api/chat", json={"question": "  What is Moonveil?  "})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names == ["sources", "token", "token", "done"]
    sources = events[0][1]
    assert sources[0]["n"] == 1 and sources[0]["title"] == "Moonveil"
    assert sources[0]["url"] == "https://eldenring.wiki.gg/wiki/Moonveil"
    assert "".join(data["text"] for name, data in events if name == "token") == (
        "Moonveil is a katana [1]."
    )
    done = events[-1][1]
    assert done["cited"] == [1]
    assert done["finish_reason"] == "stop"
    assert done["usage"]["prompt_tokens"] == 50
    assert retriever.calls == [("What is Moonveil?", 5)]  # question stripped, default k


def test_chat_sends_retrieved_chunks_to_the_llm(client: TestClient) -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["messages"] = json.loads(request.content)["messages"]
        return answering("ok")(request)

    use(FakeRetriever(), fake_groq(handler))
    client.post("/api/chat", json={"question": "What is Moonveil?"})

    user = seen["messages"][1]["content"]
    assert "[1] Moonveil > Introduction" in user
    assert user.endswith("Question: What is Moonveil?")


def test_llm_failure_mid_request_becomes_error_event(client: TestClient) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429, headers={"retry-after": "2"}, json={"error": {"message": "rate limited"}}
        )

    use(FakeRetriever(), fake_groq(handler))
    events = parse_sse(client.post("/api/chat", json={"question": "Who is Torrent?"}).text)

    assert [name for name, _ in events] == ["sources", "error"]
    assert events[1][1]["retry_after"] == 2.0
    assert "rate limited" in events[1][1]["message"]


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_invalid_question_is_rejected(client: TestClient, question: str) -> None:
    use(FakeRetriever(), fake_groq(answering("unused")))

    assert client.post("/api/chat", json={"question": question}).status_code == 422


def test_database_failure_returns_503(client: TestClient) -> None:
    use(
        FakeRetriever(error=psycopg.OperationalError("server closed the connection")),
        fake_groq(answering("unused")),
    )

    response = client.post("/api/chat", json={"question": "What is Moonveil?"})

    assert response.status_code == 503
    assert "server closed" not in response.text  # internal detail stays in the log


def test_missing_configuration_returns_503(client: TestClient) -> None:
    # _env_file=None: ignore the developer's real backend/.env.
    use(settings=Settings(_env_file=None, database_url=None, groq_api_key=None))

    response = client.post("/api/chat", json={"question": "What is Moonveil?"})

    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]

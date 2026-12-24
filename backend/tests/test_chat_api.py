"""POST /api/chat end to end, with a fake retriever and a fake Groq (no DB, no network)."""

import json
from uuid import UUID

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import optional_user
from app.config import Settings, get_settings
from app.llm import GroqClient
from app.main import app
from app.retrieval import RetrievedChunk
from app.services import get_chat_store, get_llm, get_retriever

from .fakes import ALICE, BOB, FakeChatStore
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
    return TestClient(app)  # overrides are cleared by the autouse fixture in conftest.py


def use(
    retriever=None,
    llm=None,
    settings: Settings | None = None,
    store: FakeChatStore | None = None,
    user=None,
) -> FakeChatStore:
    """Wire fakes into the app. Returns the chat store so tests can inspect what was saved."""
    store = store or FakeChatStore()
    if settings is None:  # with real settings the store comes from the (fake) pool below
        app.dependency_overrides[get_chat_store] = lambda: store
    app.dependency_overrides[optional_user] = lambda: user
    if retriever is not None:
        app.dependency_overrides[get_retriever] = lambda: retriever
    if llm is not None:
        app.dependency_overrides[get_llm] = lambda: llm
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings
    return store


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
    # _env_file=None: ignore the developer's real backend/.env (no store override, so the
    # missing DATABASE_URL is noticed).
    use(settings=Settings(_env_file=None, database_url=None, groq_api_key=None))

    response = client.post("/api/chat", json={"question": "What is Moonveil?"})

    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


# --- Saved chats ------------------------------------------------------------------------


def test_guest_answers_are_not_saved(client: TestClient) -> None:
    store = use(FakeRetriever(), fake_groq(answering("Moonveil is a katana [1].")))

    done = parse_sse(client.post("/api/chat", json={"question": "What is Moonveil?"}).text)[-1]

    assert done == ("done", done[1])
    assert done[1]["saved"] is False and done[1]["conversation_id"] is None
    assert store.saved == []


def test_signed_in_answer_starts_a_saved_chat(client: TestClient) -> None:
    store = use(FakeRetriever(), fake_groq(answering("Moonveil is a katana [1].")), user=ALICE)

    events = parse_sse(client.post("/api/chat", json={"question": "What is Moonveil?"}).text)

    done = events[-1][1]
    assert done["saved"] is True
    conversation = store.get(ALICE, UUID(done["conversation_id"]))
    assert conversation.title == "What is Moonveil?"
    assert [m.role for m in conversation.messages] == ["user", "assistant"]
    assert conversation.messages[1].content == "Moonveil is a katana [1]."
    assert conversation.messages[1].cited == [1]
    assert conversation.messages[1].sources[0]["title"] == "Moonveil"


def test_follow_up_goes_into_the_same_chat(client: TestClient) -> None:
    store = FakeChatStore()
    existing = store.add(ALICE, "Moonveil")
    use(
        FakeRetriever(),
        fake_groq(answering("It is found in Gael Tunnel [1].")),
        store=store,
        user=ALICE,
    )

    body = {"question": "Where is it found?", "conversation_id": str(existing)}
    done = parse_sse(client.post("/api/chat", json=body).text)[-1][1]

    assert done["conversation_id"] == str(existing)
    assert len(store.get(ALICE, existing).messages) == 2


def test_someone_elses_chat_is_404_and_nothing_is_streamed(client: TestClient) -> None:
    store = FakeChatStore()
    alices = store.add(ALICE, "Moonveil")
    use(FakeRetriever(), fake_groq(answering("unused")), store=store, user=BOB)

    response = client.post(
        "/api/chat", json={"question": "Where is it?", "conversation_id": str(alices)}
    )

    assert response.status_code == 404
    assert store.saved == []


def test_guest_cannot_continue_a_saved_chat(client: TestClient) -> None:
    use(FakeRetriever(), fake_groq(answering("unused")))
    body = {"question": "Where is it?", "conversation_id": "00000000-0000-4000-8000-000000000001"}

    assert client.post("/api/chat", json=body).status_code == 401


def test_failed_save_still_delivers_the_answer(client: TestClient) -> None:
    use(
        FakeRetriever(),
        fake_groq(answering("Moonveil is a katana [1].")),
        store=FakeChatStore(fail=psycopg.OperationalError("connection lost")),
        user=ALICE,
    )

    events = parse_sse(client.post("/api/chat", json={"question": "What is Moonveil?"}).text)

    assert [name for name, _ in events] == ["sources", "token", "done"]
    assert events[-1][1]["saved"] is False


def test_failed_answer_is_not_saved(client: TestClient) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "2"}, json={"error": {"message": "x"}})

    store = use(FakeRetriever(), fake_groq(handler), user=ALICE)
    client.post("/api/chat", json={"question": "What is Moonveil?"})

    assert store.saved == []

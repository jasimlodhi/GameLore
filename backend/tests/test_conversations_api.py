"""Saved-chat endpoints with an in-memory store (no database)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import optional_user
from app.history import Message, title_from
from app.main import app
from app.services import get_chat_store

from .fakes import ALICE, BOB, FakeChatStore


@pytest.fixture
def store() -> FakeChatStore:
    store = FakeChatStore()
    app.dependency_overrides[get_chat_store] = lambda: store
    return store


def client_as(user) -> TestClient:
    app.dependency_overrides[optional_user] = lambda: user
    return TestClient(app)


def test_signed_out_is_401(store: FakeChatStore) -> None:
    client = client_as(None)

    assert client.get("/api/conversations").status_code == 401
    assert client.delete(f"/api/conversations/{store.add(ALICE, 'x')}").status_code == 401


def test_list_shows_only_my_chats_newest_first(store: FakeChatStore) -> None:
    store.add(ALICE, "Moonveil")
    store.add(BOB, "Bob's secret chat")
    store.add(ALICE, "Rennala")

    chats = client_as(ALICE).get("/api/conversations").json()

    assert [c["title"] for c in chats] == ["Rennala", "Moonveil"]
    assert set(chats[0]) == {"id", "title", "updated_at"}


def test_open_a_chat_with_its_messages(store: FakeChatStore) -> None:
    sources = [{"n": 1, "title": "Moonveil", "url": "u"}]
    chat = store.add(
        ALICE,
        "Moonveil",
        [Message("user", "What is Moonveil?"), Message("assistant", "A katana [1].", sources, [1])],
    )

    body = client_as(ALICE).get(f"/api/conversations/{chat}").json()

    assert body["title"] == "Moonveil"
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]
    assert body["messages"][1]["sources"] == sources
    assert body["messages"][1]["cited"] == [1]


def test_someone_elses_chat_looks_like_it_does_not_exist(store: FakeChatStore) -> None:
    alices = store.add(ALICE, "Moonveil")
    bob = client_as(BOB)

    assert bob.get(f"/api/conversations/{alices}").status_code == 404
    assert bob.patch(f"/api/conversations/{alices}", json={"title": "mine"}).status_code == 404
    assert bob.delete(f"/api/conversations/{alices}").status_code == 404
    assert store.get(ALICE, alices).title == "Moonveil"  # untouched


def test_rename_tidies_the_title(store: FakeChatStore) -> None:
    chat = store.add(ALICE, "Moonveil")

    response = client_as(ALICE).patch(
        f"/api/conversations/{chat}", json={"title": "  Moonveil \n katana  "}
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Moonveil katana"


@pytest.mark.parametrize("title", ["", "   ", "x" * 121])
def test_rename_rejects_bad_titles(store: FakeChatStore, title: str) -> None:
    chat = store.add(ALICE, "Moonveil")

    assert (
        client_as(ALICE).patch(f"/api/conversations/{chat}", json={"title": title}).status_code
        == 422
    )


def test_delete(store: FakeChatStore) -> None:
    chat = store.add(ALICE, "Moonveil")
    client = client_as(ALICE)

    assert client.delete(f"/api/conversations/{chat}").status_code == 204
    assert client.get(f"/api/conversations/{chat}").status_code == 404


def test_bad_id_is_422(store: FakeChatStore) -> None:
    assert client_as(ALICE).get("/api/conversations/not-a-uuid").status_code == 422


def test_database_down_is_503() -> None:
    app.dependency_overrides[get_chat_store] = lambda: FakeChatStore(
        fail=psycopg.OperationalError("server closed the connection")
    )

    response = client_as(ALICE).get("/api/conversations")

    assert response.status_code == 503
    assert "server closed" not in response.text


def test_titles_from_long_questions_are_cut_at_a_word() -> None:
    question = "Where can I find every piece of the Raging Wolf armor set, and which boss " * 3

    title = title_from(question)

    assert len(title) <= 80 and title.endswith("…")
    assert not title[:-1].endswith(" ")
    assert title_from("  Who is\n Rennala? ") == "Who is Rennala?"

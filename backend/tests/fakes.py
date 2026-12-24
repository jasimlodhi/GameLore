"""In-memory stand-ins for the database-backed chat store (no network in tests)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from uuid import UUID

from app.auth import User
from app.history import Conversation, ConversationSummary, Message, title_from

ALICE = User(id="00000000-0000-4000-8000-00000000000a", email="alice@example.com")
BOB = User(id="00000000-0000-4000-8000-00000000000b", email="bob@example.com")


class FakeChatStore:
    """Same interface as app.history.ChatStore; per-user isolation mimics RLS."""

    def __init__(self, fail: Exception | None = None) -> None:
        self.conversations: dict[UUID, tuple[str, Conversation]] = {}  # id -> (owner, conv)
        self.fail = fail
        self.saved: list[tuple] = []

    def _mine(self, user: User, conversation_id: UUID) -> Conversation | None:
        owner, conv = self.conversations.get(conversation_id, (None, None))
        return conv if owner == user.id else None

    def _check(self) -> None:
        if self.fail:
            raise self.fail

    def add(self, user: User, title: str, messages: list[Message] | None = None) -> UUID:
        now = datetime.now(UTC)
        conv = Conversation(uuid.uuid4(), title, now, now, messages or [])
        self.conversations[conv.id] = (user.id, conv)
        return conv.id

    def list(self, user: User) -> list[ConversationSummary]:
        self._check()
        mine = [c for owner, c in self.conversations.values() if owner == user.id]
        mine.sort(key=lambda c: c.updated_at, reverse=True)
        return [ConversationSummary(c.id, c.title, c.updated_at) for c in mine]

    def exists(self, user: User, conversation_id: UUID) -> bool:
        self._check()
        return self._mine(user, conversation_id) is not None

    def get(self, user: User, conversation_id: UUID) -> Conversation | None:
        self._check()
        return self._mine(user, conversation_id)

    def rename(self, user: User, conversation_id: UUID, title: str):
        self._check()
        conv = self._mine(user, conversation_id)
        if conv is None:
            return None
        conv.title = title
        conv.updated_at = datetime.now(UTC)
        return ConversationSummary(conv.id, conv.title, conv.updated_at)

    def delete(self, user: User, conversation_id: UUID) -> bool:
        self._check()
        if self._mine(user, conversation_id) is None:
            return False
        del self.conversations[conversation_id]
        return True

    def save_exchange(self, user, conversation_id, question, answer, sources, cited) -> UUID:
        self._check()
        self.saved.append((user.id, conversation_id, question, answer, cited))
        if conversation_id is None:
            conversation_id = self.add(user, title_from(question))
        conv = self._mine(user, conversation_id)
        if conv is None:
            raise LookupError("conversation not found")
        conv.messages += [
            Message("user", question),
            Message("assistant", answer, sources, cited),
        ]
        return conversation_id

"""Saved chats: conversations and their messages, read and written *as the signed-in user*.

The API connects to Postgres as the database owner, which bypasses Row Level Security. So
every query here runs inside `as_user()`: a transaction that first switches to the
restricted `authenticated` role and sets the user's JWT claims, exactly like Supabase's
own Data API does. From then on `auth.uid()` is this user and the RLS policies from
migration 0003 decide which rows exist. A bug that forgets `where user_id = ...` still
cannot touch another user's chats.

Round trips matter (~200 ms each from a dev machine to Sydney, ~1 ms from AWS Sydney), so
the role switch is one `select set_config(...)`, not separate SET statements.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.auth import User

TITLE_MAX = 80  # characters kept from the first question as the chat title
LIST_LIMIT = 100  # newest chats returned to the sidebar


@dataclass
class ConversationSummary:
    id: UUID
    title: str
    updated_at: datetime


@dataclass
class Message:
    role: str  # "user" | "assistant"
    content: str
    sources: list[dict] = field(default_factory=list)
    cited: list[int] = field(default_factory=list)
    created_at: datetime | None = None


@dataclass
class Conversation:
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[Message]


def title_from(question: str) -> str:
    """First question -> chat title: one line, at most TITLE_MAX characters."""
    text = " ".join(question.split())
    if len(text) <= TITLE_MAX:
        return text
    return text[: TITLE_MAX - 1].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


class ChatStore:
    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    @contextmanager
    def as_user(self, user: User) -> Iterator[psycopg.Connection]:
        """A transaction in which the database sees this user (RLS applies)."""
        claims = json.dumps({"sub": user.id, "role": "authenticated", "email": user.email})
        with self.pool.connection() as conn, conn.transaction():
            # set_config(..., true) = SET LOCAL: undone automatically at commit/rollback,
            # so the pooled connection goes back clean.
            conn.execute(
                "select set_config('role', 'authenticated', true),"
                " set_config('request.jwt.claims', %s, true)",
                (claims,),
            )
            yield conn

    def list(self, user: User) -> list[ConversationSummary]:
        with self.as_user(user) as conn:
            rows = conn.execute(
                "select id, title, updated_at from public.conversations"
                " order by updated_at desc limit %s",
                (LIST_LIMIT,),
            ).fetchall()
        return [ConversationSummary(*row) for row in rows]

    def exists(self, user: User, conversation_id: UUID) -> bool:
        with self.as_user(user) as conn:
            row = conn.execute(
                "select 1 from public.conversations where id = %s", (conversation_id,)
            ).fetchone()
        return row is not None

    def get(self, user: User, conversation_id: UUID) -> Conversation | None:
        with self.as_user(user) as conn:
            conv = conn.execute(
                "select id, title, created_at, updated_at from public.conversations where id = %s",
                (conversation_id,),
            ).fetchone()
            if conv is None:
                return None
            cur = conn.cursor(row_factory=dict_row)
            rows = cur.execute(
                "select role, content, sources, cited, created_at from public.messages"
                " where conversation_id = %s order by id",
                (conversation_id,),
            ).fetchall()
        return Conversation(*conv, messages=[Message(**row) for row in rows])

    def rename(self, user: User, conversation_id: UUID, title: str) -> ConversationSummary | None:
        with self.as_user(user) as conn:
            row = conn.execute(
                "update public.conversations set title = %s, updated_at = now() where id = %s"
                " returning id, title, updated_at",
                (title, conversation_id),
            ).fetchone()
        return ConversationSummary(*row) if row else None

    def delete(self, user: User, conversation_id: UUID) -> bool:
        with self.as_user(user) as conn:
            cur = conn.execute(
                "delete from public.conversations where id = %s", (conversation_id,)
            )  # messages go with it (on delete cascade)
        return cur.rowcount == 1

    def save_exchange(
        self,
        user: User,
        conversation_id: UUID | None,
        question: str,
        answer: str,
        sources: list[dict],
        cited: list[int],
    ) -> UUID:
        """Store one question + answer; start a new conversation when no id is given.

        Returns the conversation id. Raises LookupError if the given conversation isn't
        this user's (RLS makes it invisible, so the update touches no row).
        """
        with self.as_user(user) as conn:
            if conversation_id is None:
                conversation_id = conn.execute(
                    "insert into public.conversations (title) values (%s) returning id",
                    (title_from(question),),
                ).fetchone()[0]
            else:
                cur = conn.execute(
                    "update public.conversations set updated_at = now() where id = %s",
                    (conversation_id,),
                )
                if cur.rowcount != 1:
                    raise LookupError("conversation not found")
            with conn.cursor() as cur:
                cur.executemany(
                    "insert into public.messages (conversation_id, role, content, sources, cited)"
                    " values (%s, %s, %s, %s, %s)",
                    [
                        (conversation_id, "user", question, Jsonb([]), []),
                        (conversation_id, "assistant", answer, Jsonb(sources), cited),
                    ],
                )
        return conversation_id

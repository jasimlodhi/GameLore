"""Prove Row Level Security on the chat tables against the real database.

Usage (from backend/):  python -m db.check_rls

Everything happens inside one transaction that is rolled back at the end, so the
database is left unchanged. Two throwaway users are created in auth.users; then, acting
as each of them (the same role switch the API uses), the script checks that:

  - a user can create and read their own conversation and messages,
  - another user sees none of it, and cannot add messages to it, rename or delete it,
  - a guest (anon role) cannot read the tables at all.

This talks to Supabase, so it is a manual check, not part of pytest (tests never hit
the network).
"""

import json
import sys
import uuid

import psycopg

from db.connection import connect


def act_as(conn: psycopg.Connection, user_id: uuid.UUID | None) -> None:
    """Switch the current transaction to a signed-in user (or the anon role for None)."""
    conn.execute("reset role")
    if user_id is None:
        conn.execute("set local role anon")
        conn.execute("select set_config('request.jwt.claims', '{\"role\": \"anon\"}', true)")
        return
    claims = json.dumps({"sub": str(user_id), "role": "authenticated"})
    conn.execute("set local role authenticated")
    conn.execute("select set_config('request.jwt.claims', %s, true)", (claims,))


def expect_denied(conn: psycopg.Connection, sql: str, params: tuple = ()) -> bool:
    """Run sql in a savepoint; True if Postgres refused it (permission or RLS check)."""
    try:
        with conn.transaction():
            cur = conn.execute(sql, params)
            # An UPDATE/DELETE that RLS filtered out "succeeds" with 0 rows.
            return cur.rowcount == 0
    except psycopg.errors.InsufficientPrivilege:
        return True


def main() -> int:
    results: list[tuple[str, bool]] = []

    def check(name: str, ok: bool) -> None:
        results.append((name, ok))
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")

    with connect(vector=False) as conn:
        conn.autocommit = False
        alice, bob = uuid.uuid4(), uuid.uuid4()
        try:
            for user in (alice, bob):
                conn.execute(
                    "insert into auth.users (id, aud, role, email) "
                    "values (%s, 'authenticated', 'authenticated', %s)",
                    (user, f"rls-check-{user}@example.invalid"),
                )

            act_as(conn, alice)
            conv = conn.execute(
                "insert into public.conversations (title) values ('Alice asks') returning id"
            ).fetchone()[0]
            conn.execute(
                "insert into public.messages (conversation_id, role, content) "
                "values (%s, 'user', 'Who is Rennala?')",
                (conv,),
            )
            own = conn.execute("select count(*) from public.messages").fetchone()[0]
            check("owner reads her own messages", own == 1)

            act_as(conn, bob)
            seen = conn.execute(
                "select (select count(*) from public.conversations), "
                "(select count(*) from public.messages)"
            ).fetchone()
            check("another user sees none of her chats", seen == (0, 0))
            check(
                "another user cannot add a message to her chat",
                expect_denied(
                    conn,
                    "insert into public.messages (conversation_id, role, content) "
                    "values (%s, 'user', 'sneaky')",
                    (conv,),
                ),
            )
            check(
                "another user cannot rename her chat",
                expect_denied(
                    conn, "update public.conversations set title = 'mine' where id = %s", (conv,)
                ),
            )
            check(
                "another user cannot delete her chat",
                expect_denied(conn, "delete from public.conversations where id = %s", (conv,)),
            )
            check(
                "another user cannot create a chat in her name",
                expect_denied(
                    conn,
                    "insert into public.conversations (user_id, title) values (%s, 'x')",
                    (alice,),
                ),
            )

            act_as(conn, None)
            check(
                "a guest cannot read the tables",
                expect_denied(conn, "select count(*) from public.conversations"),
            )
        finally:
            conn.rollback()  # leaves the database exactly as it was

    failed = [name for name, ok in results if not ok]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed (all changes rolled back).")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

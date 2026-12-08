"""Apply SQL migrations in db/migrations/ that have not been applied yet.

Usage (from backend/):  python -m db.migrate

Each file runs in its own transaction together with its bookkeeping row, so a
failing migration leaves the database unchanged and can simply be fixed and re-run.
"""

from pathlib import Path

from db.connection import connect

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def pending(applied: set[str], directory: Path = MIGRATIONS_DIR) -> list[Path]:
    """Migration files not yet applied, in filename order (0001_, 0002_, ...)."""
    return [p for p in sorted(directory.glob("*.sql")) if p.stem not in applied]


def main() -> None:
    with connect(vector=False) as conn:
        conn.execute(
            """create table if not exists public.schema_migrations (
                   version    text primary key,
                   applied_at timestamptz not null default now())"""
        )
        conn.execute("alter table public.schema_migrations enable row level security")
        conn.commit()

        applied = {row[0] for row in conn.execute("select version from public.schema_migrations")}
        todo = pending(applied)
        if not todo:
            print("Database is up to date.")
            return
        for path in todo:
            print(f"Applying {path.name} ...")
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute(
                    "insert into public.schema_migrations (version) values (%s)", (path.stem,)
                )
        print(f"Applied {len(todo)} migration(s).")


if __name__ == "__main__":
    main()

"""Application settings, loaded from environment variables.

Why pydantic-settings?
    It reads values from the environment (or a local .env file), converts
    them to the right Python types, and fails fast at startup if something
    required is missing. That means a misconfigured deployment crashes
    immediately with a clear error instead of failing on the first request.

Secrets (DATABASE_URL, GROQ_API_KEY) are SecretStr:
NEVER hardcoded, NEVER logged, NEVER sent to the frontend.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # ignore unrelated variables in the environment
    )

    app_name: str = "GameLore API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # pydantic-settings parses list fields from the environment as JSON, so in .env write e.g.
    # CORS_ORIGINS=["http://localhost:5173","https://gamelore.example.com"]
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # Postgres connection string (Supabase session pooler). SecretStr keeps it out of
    # logs and tracebacks: printing it shows '**********'. Optional so the health
    # check, tests and CI work without a database.
    database_url: SecretStr | None = None

    # Embedding model (must be the same for documents and questions).
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    # Where fastembed stores the downloaded model. Default: <repo>/data/models (git-ignored,
    # on the same drive as the project instead of the system Temp folder).
    model_cache_dir: Path = Path(__file__).resolve().parents[2] / "data" / "models"

    # --- Chat (Milestone 3) ---
    # Groq API key (console.groq.com). Optional so tests and CI run without it; /api/chat
    # answers 503 when it is missing.
    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    chat_model: str = "openai/gpt-oss-120b"
    # gpt-oss "thinks" before answering. Low effort = faster, fewer tokens; the thinking text
    # itself is never returned to us (include_reasoning=false).
    chat_reasoning_effort: Literal["low", "medium", "high"] = "low"
    # Upper bound for answer + hidden reasoning tokens. The free tier allows ~8,000 tokens per
    # minute for gpt-oss-120b, so prompt + answer must stay small.
    chat_max_tokens: int = 1024
    # How many chunks the LLM sees as sources.
    retrieval_k: int = 5

    # --- Auth (Milestone 5) ---
    # Supabase project URL (public). Used to verify sign-in tokens with the project's public
    # signing keys. Optional: without it everyone is a guest and saved chats are off.
    supabase_url: str | None = None

    # Questions per visitor in a sliding window (Groq's free tier allows ~5 questions a
    # minute in total, so these protect the shared quota).
    rate_limit_window: float = 600  # seconds
    rate_limit_guest: int = 8
    rate_limit_user: int = 25


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings instance (read the environment only once)."""
    return Settings()

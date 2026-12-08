"""Application settings, loaded from environment variables.

Why pydantic-settings?
    It reads values from the environment (or a local .env file), converts
    them to the right Python types, and fails fast at startup if something
    required is missing. That means a misconfigured deployment crashes
    immediately with a clear error instead of failing on the first request.

Secrets (Groq key, Supabase service-role key) will be added here in later
milestones. They are NEVER hardcoded and NEVER sent to the frontend.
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


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings instance (read the environment only once)."""
    return Settings()

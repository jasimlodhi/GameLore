"""Settings for the ingestion scripts, read from the environment / backend/.env.

Kept separate from app.config because the API never needs them, and the API
container should not grow settings it does not use.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ingest/config.py -> repo root is two levels above backend/
REPO_ROOT = Path(__file__).resolve().parents[2]


class IngestSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Eldenpedia on wiki.gg: active community wiki, CC BY-SA 4.0.
    wiki_api_url: str = "https://eldenring.wiki.gg/api.php"
    wiki_base_url: str = "https://eldenring.wiki.gg/wiki/"
    wiki_license: str = "CC BY-SA 4.0"

    # Wikis ask automated clients to identify themselves. Add a way to reach you
    # (e.g. your GitHub repo URL) in .env; keep personal emails out of the code.
    wiki_user_agent: str = "GameLore/0.1 (educational RAG project; non-commercial)"

    # Politeness: minimum seconds between requests to the wiki.
    wiki_request_interval: float = 1.0

    # Where raw and cleaned data go. data/ is git-ignored (CC BY-SA text is not committed).
    data_dir: Path = REPO_ROOT / "data"


@lru_cache
def get_ingest_settings() -> IngestSettings:
    return IngestSettings()

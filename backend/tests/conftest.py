"""Shared test setup: tests never read the developer's backend/.env or reach the network."""

import pytest

from app.config import Settings, get_settings
from app.main import app
from app.ratelimit import RateLimiter, get_rate_limiter


def offline_settings() -> Settings:
    # _env_file=None ignores backend/.env; the explicit Nones also override real
    # environment variables, so nothing can point a test at Supabase or Groq.
    return Settings(_env_file=None, database_url=None, groq_api_key=None, supabase_url=None)


@pytest.fixture(autouse=True)
def _offline():
    app.dependency_overrides[get_settings] = offline_settings
    # A fresh limiter per request: tests share one app, so counts would otherwise pile up
    # across tests. test_ratelimit.py installs its own.
    app.dependency_overrides[get_rate_limiter] = lambda: RateLimiter()
    yield
    app.dependency_overrides.clear()

"""Sliding-window limits with a fake clock, and the 429 response from /api/chat."""

import pytest
from fastapi.testclient import TestClient

from app.auth import optional_user
from app.config import Settings, get_settings
from app.main import app
from app.ratelimit import RateLimiter, get_rate_limiter

from .fakes import ALICE, BOB


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit_then_says_how_long_to_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(clock)

    assert [limiter.check("ip:1", 3, 60) for _ in range(3)] == [None, None, None]
    clock.now += 20
    assert limiter.check("ip:1", 3, 60) == pytest.approx(40)  # oldest hit expires at +60


def test_window_slides() -> None:
    clock = Clock()
    limiter = RateLimiter(clock)
    for _ in range(3):
        limiter.check("ip:1", 3, 60)

    clock.now += 60
    assert limiter.check("ip:1", 3, 60) is None


def test_visitors_are_counted_separately() -> None:
    limiter = RateLimiter(Clock())
    for _ in range(3):
        limiter.check("ip:1", 3, 60)

    assert limiter.check("ip:1", 3, 60) is not None
    assert limiter.check("ip:2", 3, 60) is None


def test_refused_requests_do_not_extend_the_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(clock)
    for _ in range(2):
        limiter.check("k", 2, 60)
    for _ in range(5):
        limiter.check("k", 2, 60)  # refused, not recorded

    clock.now += 60
    assert limiter.check("k", 2, 60) is None


def test_idle_visitors_are_forgotten_when_full(monkeypatch) -> None:
    monkeypatch.setattr("app.ratelimit.MAX_KEYS", 3)
    clock = Clock()
    limiter = RateLimiter(clock)
    for key in ("a", "b", "c"):
        limiter.check(key, 5, 60)

    clock.now += 61
    limiter.check("d", 5, 60)

    assert set(limiter._hits) == {"d"}


# --- /api/chat -----------------------------------------------------------------------------


@pytest.fixture
def limited():
    limiter = RateLimiter(Clock())
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        database_url=None,
        groq_api_key=None,
        supabase_url=None,
        rate_limit_guest=1,
        rate_limit_user=2,
        rate_limit_window=600,
    )
    return TestClient(app)


def ask(client: TestClient, user=None) -> int:
    app.dependency_overrides[optional_user] = lambda: user
    # Without a database the request fails with 503 *after* the limit check, which is
    # enough to see whether the limiter let it through.
    return client.post("/api/chat", json={"question": "What is Moonveil?"}).status_code


def test_guest_over_the_limit_gets_429_with_retry_after(limited: TestClient) -> None:
    assert ask(limited) == 503  # allowed (then no database)
    response = limited.post("/api/chat", json={"question": "Again?"})

    assert response.status_code == 429
    assert response.headers["retry-after"] == "600"
    assert "Sign in for a higher limit" in response.json()["detail"]


def test_signed_in_users_have_their_own_higher_limit(limited: TestClient) -> None:
    assert ask(limited) == 503
    assert ask(limited) == 429  # guest used up

    assert ask(limited, ALICE) == 503
    assert ask(limited, ALICE) == 503
    assert ask(limited, ALICE) == 429
    assert ask(limited, BOB) == 503  # per account, not shared

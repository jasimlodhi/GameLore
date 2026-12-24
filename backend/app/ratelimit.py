"""Per-visitor question limits, so a few visitors can't use up the free Groq quota for everyone.

Sliding window: each visitor (signed-in user id, or client IP for guests) may ask at most N
questions in the last `window` seconds. Over the limit -> 429 with Retry-After, and the
frontend counts down before "Try again".

The counters live in this process's memory. That's right for one container; with several
API instances behind a load balancer they would need a shared store (e.g. Redis), and the
client IP must come from the trusted proxy's X-Forwarded-For (uvicorn --proxy-headers).
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request

from app.auth import User, optional_user
from app.config import Settings, get_settings

MAX_KEYS = 10_000  # visitors tracked at once; idle ones are dropped first


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float) -> float | None:
        """Record one request. Returns None if allowed, else seconds until a slot frees up."""
        now = self._clock()
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                if len(self._hits) >= MAX_KEYS:
                    self._forget_idle(now, window)
                hits = self._hits[key] = deque()
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                return hits[0] + window - now
            hits.append(now)
            return None

    def _forget_idle(self, now: float, window: float) -> None:
        idle = [k for k, hits in self._hits.items() if not hits or hits[-1] <= now - window]
        for key in idle:
            del self._hits[key]
        if len(self._hits) >= MAX_KEYS:  # still full: drop the least recently active
            oldest = sorted(self._hits, key=lambda k: self._hits[k][-1])[: MAX_KEYS // 10]
            for key in oldest:
                del self._hits[key]


def get_rate_limiter(request: Request) -> RateLimiter:
    state = request.app.state
    if getattr(state, "rate_limiter", None) is None:
        state.rate_limiter = RateLimiter()
    return state.rate_limiter


def limit_questions(
    request: Request,
    user: User | None = Depends(optional_user),
    limiter: RateLimiter = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
) -> None:
    """Dependency for /api/chat: raise 429 when this visitor asked too much recently."""
    if user is not None:
        key, limit = f"user:{user.id}", settings.rate_limit_user
    else:
        host = request.client.host if request.client else "unknown"
        key, limit = f"ip:{host}", settings.rate_limit_guest
    wait = limiter.check(key, limit, settings.rate_limit_window)
    if wait is not None:
        seconds = max(1, math.ceil(wait))
        who = "" if user else " Sign in for a higher limit."
        raise HTTPException(
            429,
            f"You've asked a lot of questions in a short time. Try again in {seconds} s.{who}",
            headers={"Retry-After": str(seconds)},
        )

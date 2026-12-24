"""Who is calling? Verify Supabase access tokens (JWTs) sent as `Authorization: Bearer ...`.

The frontend signs in with Supabase Auth and gets an access token: a JSON payload (user id in
`sub`, `email`, `role`, expiry `exp`, audience `aud`, issuer `iss`) signed with the project's
private key. We check it with the matching *public* key, which Supabase publishes at
`<project>/auth/v1/.well-known/jwks.json`, so the backend needs no Supabase secret.

- No token -> guest (`None`). Guests may chat; saved chats need a user.
- Token present but invalid or expired -> 401. Never silently treated as a guest, so the
  frontend notices and refreshes the session.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

log = logging.getLogger(__name__)

# Supabase signs with ES256 (ECC P-256) or RS256. Listing the accepted algorithms explicitly
# blocks the classic attacks (alg "none", or HS256 using the public key as an HMAC secret).
ALGORITHMS = ["ES256", "RS256"]
AUDIENCE = "authenticated"
LEEWAY_SECONDS = 30  # tolerate small clock differences between Supabase and this server


@dataclass(frozen=True)
class User:
    id: str  # auth.users.id (uuid)
    email: str | None = None


class AuthError(Exception):
    """The token was present but not acceptable (becomes a 401)."""


class KeySource(Protocol):
    """What we need from jwt.PyJWKClient (tests pass a fake holding a local key)."""

    def get_signing_key_from_jwt(self, token: str) -> jwt.PyJWK: ...


def project_url(supabase_url: str) -> str:
    """Accept the URL with or without a trailing slash or the /rest/v1 API path."""
    url = supabase_url.strip().rstrip("/")
    return url.removesuffix("/rest/v1")


class TokenVerifier:
    def __init__(self, supabase_url: str, keys: KeySource | None = None) -> None:
        self.issuer = f"{project_url(supabase_url)}/auth/v1"
        # PyJWKClient downloads the public keys once and caches them; a token signed with
        # an unknown key id (after a key rotation) triggers one re-download.
        self._keys = keys or jwt.PyJWKClient(
            f"{self.issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600, timeout=10
        )

    def verify(self, token: str) -> User:
        try:
            key = self._keys.get_signing_key_from_jwt(token)
        except jwt.PyJWKClientConnectionError as exc:
            # Our problem, not the caller's: we can't fetch the public keys right now.
            raise ConnectionError("Could not fetch the Supabase signing keys") from exc
        except (jwt.PyJWKClientError, jwt.InvalidTokenError) as exc:
            raise AuthError(f"unknown signing key or malformed token: {exc}") from exc

        try:
            claims = jwt.decode(
                token,
                key.key,
                algorithms=ALGORITHMS,
                audience=AUDIENCE,
                issuer=self.issuer,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        except jwt.InvalidTokenError as exc:
            raise AuthError(str(exc)) from exc

        # Supabase also issues tokens for the "anon" role (the public key itself is one);
        # only real signed-in users count.
        if claims.get("role") != "authenticated":
            raise AuthError(f"role {claims.get('role')!r} is not a signed-in user")
        return User(id=claims["sub"], email=claims.get("email"))


def get_token_verifier(request: Request, settings: Settings = Depends(get_settings)):
    """The shared verifier, or None when SUPABASE_URL is not set (sign-in disabled)."""
    if not settings.supabase_url:
        return None
    state = request.app.state
    if getattr(state, "token_verifier", None) is None:
        state.token_verifier = TokenVerifier(settings.supabase_url)
    return state.token_verifier


_bearer = HTTPBearer(auto_error=False)  # missing header -> None instead of an automatic 403


def optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    verifier: TokenVerifier | None = Depends(get_token_verifier),
) -> User | None:
    """Sync dependency (FastAPI runs it in a worker thread; the key download can block)."""
    if credentials is None:
        return None
    if verifier is None:
        raise HTTPException(503, "Sign-in is not configured on this server (SUPABASE_URL).")
    try:
        return verifier.verify(credentials.credentials)
    except AuthError as exc:
        log.info("Rejected access token: %s", exc)
        raise HTTPException(
            401,
            "Your session has expired or is invalid. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except ConnectionError as exc:
        log.warning("%s", exc)
        raise HTTPException(503, "The sign-in service is not reachable right now.") from exc


def require_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(401, "Sign in to use this.", headers={"WWW-Authenticate": "Bearer"})
    return user

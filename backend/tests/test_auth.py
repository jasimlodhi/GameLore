"""Token verification with locally generated keys (no network, no Supabase)."""

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.auth import AuthError, TokenVerifier, get_token_verifier, project_url
from app.main import app

PROJECT = "https://abcdefghijklmnopqrst.supabase.co"
ISSUER = f"{PROJECT}/auth/v1"
USER_ID = "3f2a8c1e-0000-4000-8000-000000000001"

PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


class FakeKeys:
    """Stands in for jwt.PyJWKClient: always returns our test public key."""

    def __init__(self, known_kid: str = "test-key") -> None:
        self.known_kid = known_kid

    def get_signing_key_from_jwt(self, token: str):
        kid = jwt.get_unverified_header(token).get("kid")
        if kid != self.known_kid:
            raise jwt.PyJWKClientError(f'Unable to find a signing key that matches: "{kid}"')
        return SimpleNamespace(key=PRIVATE_KEY.public_key())


def make_token(key=PRIVATE_KEY, kid="test-key", algorithm="ES256", **overrides) -> str:
    now = int(time.time())
    claims = {
        "sub": USER_ID,
        "email": "tarnished@example.com",
        "role": "authenticated",
        "aud": "authenticated",
        "iss": ISSUER,
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}  # None = leave the claim out
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": kid})


@pytest.fixture
def verifier() -> TokenVerifier:
    return TokenVerifier(PROJECT, keys=FakeKeys())


def test_valid_token_gives_the_user(verifier: TokenVerifier) -> None:
    user = verifier.verify(make_token())

    assert user.id == USER_ID
    assert user.email == "tarnished@example.com"


@pytest.mark.parametrize(
    ("description", "token"),
    [
        ("expired", lambda: make_token(exp=int(time.time()) - 120)),
        ("wrong audience", lambda: make_token(aud="something-else")),
        ("other project", lambda: make_token(iss="https://other.supabase.co/auth/v1")),
        ("signed with another key", lambda: make_token(key=OTHER_KEY)),
        ("unknown key id", lambda: make_token(kid="rotated-away")),
        ("anon role (the public key itself)", lambda: make_token(role="anon")),
        ("no user id", lambda: make_token(sub=None)),
        ("no expiry", lambda: make_token(exp=None)),
        ("HS256 with a guessed secret", lambda: make_token(key="s" * 40, algorithm="HS256")),
        ("not a JWT", lambda: "not-a-token"),
    ],
)
def test_bad_tokens_are_rejected(verifier: TokenVerifier, description: str, token) -> None:
    with pytest.raises(AuthError):
        verifier.verify(token())


def test_small_clock_skew_is_tolerated(verifier: TokenVerifier) -> None:
    # Expired 10 s ago, within the 30 s leeway.
    assert verifier.verify(make_token(exp=int(time.time()) - 10)).id == USER_ID


def test_project_url_accepts_the_data_api_form() -> None:
    assert project_url(f"{PROJECT}/rest/v1/") == PROJECT
    assert project_url(f"{PROJECT}/") == PROJECT


# --- /api/me through FastAPI ---------------------------------------------------------------


@pytest.fixture
def client():
    app.dependency_overrides[get_token_verifier] = lambda: TokenVerifier(PROJECT, keys=FakeKeys())
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_me_with_a_valid_token(client: TestClient) -> None:
    response = client.get("/api/me", headers={"Authorization": f"Bearer {make_token()}"})

    assert response.status_code == 200
    assert response.json() == {"id": USER_ID, "email": "tarnished@example.com"}


def test_me_without_a_token_is_401(client: TestClient) -> None:
    response = client.get("/api/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Sign in to use this."


def test_me_with_an_expired_token_is_401_not_guest(client: TestClient) -> None:
    expired = make_token(exp=int(time.time()) - 3600)
    response = client.get("/api/me", headers={"Authorization": f"Bearer {expired}"})

    assert response.status_code == 401
    assert "sign in again" in response.json()["detail"]
    assert response.headers["www-authenticate"] == "Bearer"


def test_token_without_auth_configured_is_503() -> None:
    app.dependency_overrides[get_token_verifier] = lambda: None
    try:
        response = TestClient(app).get("/api/me", headers={"Authorization": "Bearer x.y.z"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503

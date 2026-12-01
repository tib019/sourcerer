"""OAuth/JWT-Verifikation + Mandantentrennung (ADR-011) — offline, ohne Supabase.

Tokens werden hier selbst signiert (HS256 und ES256 via Fake-JWKS), damit genau die
Prüfungen getestet werden, die in Produktion gegen echte Supabase-Tokens laufen.
"""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.auth import SupabaseJwtVerifier
from app.config import Settings
from app.errors import AuthenticationError
from app.main import create_app

SUPABASE_URL = "https://projekt.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
SECRET = "test-secret-mit-mindestens-32-zeichen-laenge!"


def make_token(
    sub: str = "user-a",
    *,
    key=SECRET,
    algorithm: str = "HS256",
    headers: dict | None = None,
    **overrides,
) -> str:
    now = int(time.time())
    claims = {
        "sub": sub,
        "aud": "authenticated",
        "iss": ISSUER,
        "role": "authenticated",
        "exp": now + 3600,
        "iat": now,
        "email": f"{sub}@example.com",
        "user_metadata": {"full_name": f"Name {sub}", "avatar_url": "https://img/x.png"},
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=algorithm, headers=headers)


@pytest.fixture()
def verifier() -> SupabaseJwtVerifier:
    return SupabaseJwtVerifier(supabase_url=SUPABASE_URL, jwt_secret=SECRET)


class TestVerifier:
    def test_valid_token_yields_user(self, verifier):
        user = verifier.verify(make_token("user-a"))
        assert user.id == "user-a"
        assert user.email == "user-a@example.com"
        assert user.name == "Name user-a"
        assert user.avatar_url == "https://img/x.png"

    @pytest.mark.parametrize(
        "overrides",
        [
            {"exp": int(time.time()) - 3600},  # abgelaufen
            {"aud": "anon"},  # falsche Audience (z. B. anon-Key)
            {"iss": "https://fremd.supabase.co/auth/v1"},  # fremdes Projekt
            {"sub": None},  # kein Nutzer
            {"role": "service_role"},  # Service-Key darf kein User sein
        ],
    )
    def test_rejects_invalid_claims(self, verifier, overrides):
        with pytest.raises(AuthenticationError):
            verifier.verify(make_token(**overrides))

    def test_rejects_wrong_signature(self, verifier):
        with pytest.raises(AuthenticationError):
            verifier.verify(make_token(key="anderes-secret-mit-genug-laenge-12345"))

    def test_rejects_alg_none(self, verifier):
        token = jwt.encode(
            {"sub": "x", "aud": "authenticated", "iss": ISSUER, "exp": 9999999999},
            None,
            algorithm="none",
        )
        with pytest.raises(AuthenticationError):
            verifier.verify(token)

    def test_rejects_garbage(self, verifier):
        with pytest.raises(AuthenticationError):
            verifier.verify("kein.jwt.token")

    def test_asymmetric_es256_via_jwks(self):
        private_key = ec.generate_private_key(ec.SECP256R1())

        class FakeJwks:
            def get_signing_key_from_jwt(self, token):
                return jwt.PyJWK.from_dict(
                    {**jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key(),
                                                         as_dict=True),
                     "alg": "ES256", "kid": "k1"}
                )

        verifier = SupabaseJwtVerifier(supabase_url=SUPABASE_URL, jwks_client=FakeJwks())
        token = make_token("user-es", key=private_key, algorithm="ES256",
                           headers={"kid": "k1"})
        assert verifier.verify(token).id == "user-es"
        # HS256-Token darf im asymmetrischen Modus nicht durchgehen (Alg-Confusion)
        with pytest.raises(AuthenticationError):
            verifier.verify(make_token("user-es"))


@pytest.fixture()
def client() -> TestClient:
    settings = Settings(
        providers="fake", auth="supabase", supabase_url=SUPABASE_URL,
        supabase_jwt_secret=SECRET,
    )
    return TestClient(create_app(settings))


def auth(sub: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(sub)}"}


class TestApiWithAuth:
    def test_health_stays_public(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["auth"] == "supabase"

    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/notebooks"),
            ("post", "/notebooks"),
            ("get", "/me"),
            ("get", "/notebooks/x/documents"),
            ("post", "/notebooks/x/chat"),
            ("delete", "/notebooks/x"),
        ],
    )
    def test_requires_token(self, client, method, path):
        response = getattr(client, method)(path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"

    def test_invalid_token_401(self, client):
        response = client.get("/notebooks", headers={"Authorization": "Bearer kaputt"})
        assert response.status_code == 401

    def test_me_returns_profile(self, client):
        body = client.get("/me", headers=auth("user-a")).json()
        assert body["id"] == "user-a"
        assert body["email"] == "user-a@example.com"
        assert body["auth"] == "supabase"

    def test_users_are_isolated(self, client):
        created = client.post("/notebooks", json={"name": "Geheim"}, headers=auth("user-a"))
        assert created.status_code == 201
        nb = created.json()["id"]
        upload = client.post(
            f"/notebooks/{nb}/documents/text",
            json={"name": "a.txt", "text": "Die Hauptstadt von Frankreich ist Paris."},
            headers=auth("user-a"),
        )
        assert upload.status_code == 201

        # user-a sieht sein Notebook, user-b nicht
        assert [n["id"] for n in client.get("/notebooks", headers=auth("user-a")).json()] == [nb]
        assert client.get("/notebooks", headers=auth("user-b")).json() == []

        # Fremdzugriff auf JEDEN Notebook-Endpoint → 404 (keine ID-Enumeration)
        b = auth("user-b")
        for method, path, kwargs in [
            ("get", f"/notebooks/{nb}/documents", {}),
            ("post", f"/notebooks/{nb}/chat", {"json": {"question": "Hauptstadt?"}}),
            ("post", f"/notebooks/{nb}/documents/text", {"json": {"name": "x", "text": "y"}}),
            ("post", f"/notebooks/{nb}/documents", {"files": {"file": ("a.txt", b"x")}}),
            ("post", f"/notebooks/{nb}/report", {}),
            ("post", f"/notebooks/{nb}/audio-overview", {}),
            ("post", f"/notebooks/{nb}/reset", {}),
            ("delete", f"/notebooks/{nb}", {}),
        ]:
            response = getattr(client, method)(path, headers=b, **kwargs)
            assert response.status_code == 404, (method, path)

        # … und nichts davon hat user-a's Daten verändert
        docs = client.get(f"/notebooks/{nb}/documents", headers=auth("user-a")).json()
        assert [d["name"] for d in docs] == ["a.txt"]

    def test_owner_can_delete(self, client):
        nb = client.post("/notebooks", json={"name": "X"}, headers=auth("user-a")).json()["id"]
        assert client.delete(f"/notebooks/{nb}", headers=auth("user-a")).status_code == 204
        assert client.get("/notebooks", headers=auth("user-a")).json() == []


def test_auth_off_keeps_single_user_demo():
    client = TestClient(create_app(Settings(providers="fake")))
    assert client.get("/health").json()["auth"] == "off"
    assert client.post("/notebooks", json={"name": "Demo"}).status_code == 201
    assert len(client.get("/notebooks").json()) == 1
    assert client.get("/me").json()["id"] is None


def test_settings_validation():
    with pytest.raises(ValueError):
        Settings(providers="fake", auth="magic").validate()
    with pytest.raises(ValueError):
        Settings(providers="fake", auth="supabase", supabase_url="").validate()

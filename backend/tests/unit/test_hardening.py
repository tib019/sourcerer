"""Produktions-Härtung: Rate-Limit pro Nutzer, Security-Header, abschaltbare API-Doku."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import RateLimitExceededError
from app.main import create_app
from app.ratelimit import RateLimiter
from tests.unit.test_auth import SECRET, SUPABASE_URL, auth


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class TestRateLimiter:
    def test_allows_up_to_limit_then_raises_with_retry_after(self):
        clock = FakeClock()
        limiter = RateLimiter(2, window_s=3600, clock=clock)
        limiter.check("u")
        clock.now += 10
        limiter.check("u")
        with pytest.raises(RateLimitExceededError) as info:
            limiter.check("u")
        # ältester Treffer bei t=1000 → frei ab t=4600, jetzt t=1010
        assert info.value.retry_after == 3590

    def test_window_slides(self):
        clock = FakeClock()
        limiter = RateLimiter(1, window_s=60, clock=clock)
        limiter.check("u")
        clock.now += 60
        limiter.check("u")  # alter Treffer ist aus dem Fenster gefallen

    def test_keys_are_independent(self):
        limiter = RateLimiter(1, clock=FakeClock())
        limiter.check("a")
        limiter.check("b")
        with pytest.raises(RateLimitExceededError):
            limiter.check("a")

    def test_zero_disables(self):
        limiter = RateLimiter(0, clock=FakeClock())
        for _ in range(100):
            limiter.check("u")


def _client(**overrides) -> TestClient:
    return TestClient(create_app(Settings(providers="fake", **overrides)))


class TestRateLimitApi:
    def test_chat_returns_429_with_retry_after(self):
        client = _client(rate_limit_per_hour=2)
        nb = client.post("/notebooks", json={"name": "n"}).json()["id"]
        for _ in range(2):
            assert client.post(f"/notebooks/{nb}/chat", json={"question": "x"}).status_code == 200
        response = client.post(f"/notebooks/{nb}/chat", json={"question": "x"})
        assert response.status_code == 429
        assert int(response.headers["Retry-After"]) > 0
        assert "Limit 2" in response.json()["detail"]

    def test_limit_spans_all_cost_endpoints(self):
        client = _client(rate_limit_per_hour=1)
        nb = client.post("/notebooks", json={"name": "n"}).json()["id"]
        assert client.post(f"/notebooks/{nb}/documents/text",
                           json={"name": "t", "text": "Hallo Welt."}).status_code == 201
        assert client.post(f"/notebooks/{nb}/report").status_code == 429

    def test_free_endpoints_are_not_counted(self):
        client = _client(rate_limit_per_hour=1)
        nb = client.post("/notebooks", json={"name": "n"}).json()["id"]
        for _ in range(5):
            assert client.get(f"/notebooks/{nb}/documents").status_code == 200
            assert client.get("/notebooks").status_code == 200
        assert client.post(f"/notebooks/{nb}/chat", json={"question": "x"}).status_code == 200

    def test_limit_is_per_user(self):
        client = TestClient(create_app(Settings(
            providers="fake", auth="supabase", supabase_url=SUPABASE_URL,
            supabase_jwt_secret=SECRET, rate_limit_per_hour=1,
        )))
        nb_a = client.post("/notebooks", json={"name": "a"}, headers=auth("a")).json()["id"]
        nb_b = client.post("/notebooks", json={"name": "b"}, headers=auth("b")).json()["id"]

        def chat(nb: str, user: str) -> int:
            return client.post(f"/notebooks/{nb}/chat", json={"question": "x"},
                               headers=auth(user)).status_code

        assert chat(nb_a, "a") == 200
        assert chat(nb_a, "a") == 429
        assert chat(nb_b, "b") == 200

    def test_foreign_notebook_does_not_consume_quota(self):
        client = TestClient(create_app(Settings(
            providers="fake", auth="supabase", supabase_url=SUPABASE_URL,
            supabase_jwt_secret=SECRET, rate_limit_per_hour=1,
        )))
        nb_a = client.post("/notebooks", json={"name": "a"}, headers=auth("a")).json()["id"]
        nb_b = client.post("/notebooks", json={"name": "b"}, headers=auth("b")).json()["id"]

        def chat(nb: str, user: str) -> int:
            return client.post(f"/notebooks/{nb}/chat", json={"question": "x"},
                               headers=auth(user)).status_code

        assert chat(nb_a, "b") == 404
        assert chat(nb_b, "b") == 200


class TestSecurityHeaders:
    def test_api_responses_carry_headers(self):
        response = _client().get("/health")
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["Content-Security-Policy"].startswith("default-src 'none'")

    def test_error_responses_carry_headers_too(self):
        response = _client().get("/notebooks/gibts-nicht/documents")
        assert response.status_code == 404
        assert response.headers["X-Content-Type-Options"] == "nosniff"

    def test_swagger_ui_keeps_working_without_strict_csp(self):
        response = _client().get("/docs")
        assert response.status_code == 200
        assert "Content-Security-Policy" not in response.headers


class TestApiDocsToggle:
    def test_docs_on_by_default(self):
        client = _client()
        assert client.get("/openapi.json").status_code == 200

    @pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
    def test_docs_off_hides_everything(self, path):
        assert _client(api_docs="off").get(path).status_code == 404

    def test_invalid_values_are_rejected(self):
        with pytest.raises(ValueError):
            Settings(providers="fake", api_docs="maybe").validate()
        with pytest.raises(ValueError):
            Settings(providers="fake", rate_limit_per_hour=-1).validate()

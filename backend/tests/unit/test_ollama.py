"""OllamaEmbeddings / OllamaChat gegen eine nachgebaute Ollama-API (httpx.MockTransport).

Geprüft wird der Vertrag mit Ollama (Request-Form, Antwort-Parsing, Fehlerbilder)
und die Verdrahtung in der App — ohne laufendes Ollama, also CI-tauglich.
"""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import OPENAI_MIN_SCORE, Settings
from app.errors import ProviderUnavailableError
from app.main import create_app
from app.providers.ollama import OllamaChat, OllamaClient, OllamaEmbeddings


def _client(handler) -> tuple[OllamaClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    http = httpx.Client(transport=httpx.MockTransport(recording))
    return OllamaClient(base_url="http://ollama.test:11434/", http_client=http), seen


def _embed_ok(dimension: int = 3):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        vectors = [[0.1 * (i + 1)] * dimension for i, _ in enumerate(body["input"])]
        return httpx.Response(200, json={"embeddings": vectors, "prompt_eval_count": 7})

    return handler


# --- Embeddings ----------------------------------------------------------------


def test_embed_sends_batch_request_and_returns_vectors():
    client, seen = _client(_embed_ok())
    embedder = OllamaEmbeddings(client, model="bge-m3")

    vectors = embedder.embed(["eins", "zwei"])

    assert len(vectors) == 2 and all(len(v) == 3 for v in vectors)
    assert len(seen) == 1, "ein Batch-Request, nicht einer pro Text"
    assert str(seen[0].url) == "http://ollama.test:11434/api/embed"
    assert json.loads(seen[0].content) == {"model": "bge-m3", "input": ["eins", "zwei"]}


def test_embed_empty_list_makes_no_request():
    client, seen = _client(_embed_ok())
    assert OllamaEmbeddings(client, model="bge-m3").embed([]) == []
    assert seen == []


def test_dimension_is_learned_from_the_model():
    client, seen = _client(_embed_ok(dimension=1024))
    embedder = OllamaEmbeddings(client, model="bge-m3")

    assert embedder.dimension == 1024
    assert embedder.dimension == 1024
    assert len(seen) == 1, "Dimension wird nur einmal ermittelt"


def test_embed_count_mismatch_is_a_loud_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})

    client, _ = _client(handler)
    with pytest.raises(ProviderUnavailableError, match="1 Embeddings für 2 Texte"):
        OllamaEmbeddings(client, model="bge-m3").embed(["a", "b"])


def test_embed_dimension_change_is_rejected():
    dims = iter([3, 4])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.5] * next(dims)]})

    client, _ = _client(handler)
    embedder = OllamaEmbeddings(client, model="bge-m3")
    embedder.embed(["a"])
    with pytest.raises(ProviderUnavailableError, match="wechselte von 3 auf 4"):
        embedder.embed(["b"])


# --- Chat ----------------------------------------------------------------------


def test_chat_sends_non_streaming_request_with_low_temperature():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": "Antwort [1]"},
                "done": True,
                "prompt_eval_count": 120,
                "eval_count": 15,
            },
        )

    client, seen = _client(handler)
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]

    response = OllamaChat(client, model="qwen2.5:7b").complete(messages)

    assert response.text == "Antwort [1]"
    assert (response.prompt_tokens, response.completion_tokens) == (120, 15)
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "http://ollama.test:11434/api/chat"
    assert body["model"] == "qwen2.5:7b"
    assert body["messages"] == messages
    assert body["stream"] is False
    assert body["options"] == {"temperature": 0.1}


def test_chat_without_token_counts_defaults_to_zero():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"content": "ok"}})

    client, _ = _client(handler)
    response = OllamaChat(client, model="m").complete([{"role": "user", "content": "x"}])
    assert (response.prompt_tokens, response.completion_tokens) == (0, 0)


def test_chat_response_without_content_is_rejected():
    client, _ = _client(lambda r: httpx.Response(200, json={"done": True}))
    with pytest.raises(ProviderUnavailableError, match="message.content"):
        OllamaChat(client, model="m").complete([{"role": "user", "content": "x"}])


# --- Fehlerbilder des Servers ----------------------------------------------------


def test_missing_model_surfaces_ollamas_error_message():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": 'model "qwen2.5:7b" not found'})

    client, _ = _client(handler)
    with pytest.raises(ProviderUnavailableError, match='404.*model "qwen2.5:7b" not found'):
        OllamaChat(client, model="qwen2.5:7b").complete([{"role": "user", "content": "x"}])


def test_unreachable_server_is_a_provider_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client, _ = _client(handler)
    with pytest.raises(ProviderUnavailableError, match="nicht erreichbar"):
        OllamaEmbeddings(client, model="bge-m3").embed(["a"])


def test_non_json_answer_is_a_provider_error():
    client, _ = _client(lambda r: httpx.Response(200, text="<html>proxy</html>"))
    with pytest.raises(ProviderUnavailableError, match="kein JSON"):
        OllamaEmbeddings(client, model="bge-m3").embed(["a"])


# --- Konfiguration und App-Verdrahtung --------------------------------------------


def _ollama_settings(**overrides) -> Settings:
    values = {"providers": "ollama", "ollama_url": "http://ollama.test:11434"}
    values.update(overrides)
    return Settings(**values)


def test_ollama_settings_need_no_cloud_keys():
    settings = _ollama_settings()
    settings.validate()  # kein OPENAI/PINECONE/SUPABASE nötig
    assert settings.min_score == OPENAI_MIN_SCORE


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"ollama_url": "ollama:11434"}, "OLLAMA_URL"),
        ({"ollama_chat_model": ""}, "OLLAMA_CHAT_MODEL"),
        ({"providers": "local"}, "'fake', 'openai' oder 'ollama'"),
    ],
)
def test_invalid_ollama_settings_are_rejected(overrides, message):
    with pytest.raises(ValueError, match=message):
        _ollama_settings(**overrides).validate()


def test_app_starts_in_ollama_mode_without_contacting_ollama():
    """Start darf kein Modell anfragen — sonst bricht der Container-Healthcheck."""
    client = TestClient(create_app(_ollama_settings()))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["providers"] == "ollama"


def test_unreachable_ollama_maps_to_503_not_500():
    client = TestClient(
        create_app(_ollama_settings(ollama_url="http://127.0.0.1:9")),
        raise_server_exceptions=False,
    )
    notebook = client.post("/notebooks", json={"name": "lokal"}).json()
    response = client.post(
        f"/notebooks/{notebook['id']}/documents/text",
        json={"name": "notiz.txt", "text": "Ein Satz, der eingebettet werden soll."},
    )
    assert response.status_code == 503
    assert "Ollama" in response.json()["detail"]

"""Selbst gehostete Modelle über Ollama (ADR-013).

Zwei Implementierungen hinter den bestehenden Interfaces (ADR-006):
- ``OllamaEmbeddings`` → ``POST /api/embed`` (Batch, ein Request pro Aufruf)
- ``OllamaChat``       → ``POST /api/chat`` mit ``stream: false``

Bewusst die native Ollama-API über httpx statt eines weiteren SDKs: zwei
Endpunkte, eine Abhängigkeit weniger, und der HTTP-Client ist injizierbar —
die Tests laufen gegen ``httpx.MockTransport``, ganz ohne laufendes Ollama.

Keine Daten verlassen den Server: Embeddings und Antworten entstehen dort,
wo Ollama läuft (lokal, im eigenen Rechenzentrum, im Cluster).
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from app.errors import ProviderUnavailableError
from app.providers.embeddings import EmbeddingProvider
from app.providers.llm import LLMProvider, LLMResponse

logger = logging.getLogger("sourcerer.providers")

DEFAULT_BASE_URL = "http://localhost:11434"
# Lokale Modelle brauchen beim ersten Aufruf Ladezeit (Gewichte in den RAM/VRAM).
DEFAULT_TIMEOUT_S = 120.0


class OllamaClient:
    """Dünner JSON-Client für die Ollama-REST-API mit klaren Fehlern."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._http = http_client or httpx.Client(timeout=timeout_s)

    @property
    def base_url(self) -> str:
        return self._base_url

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self._base_url}{path}"
        try:
            response = self._http.post(url, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Ollama unter {self._base_url} nicht erreichbar ({type(exc).__name__})."
            ) from exc
        if response.status_code >= 400:
            raise ProviderUnavailableError(
                f"Ollama antwortete {response.status_code} auf {path}: "
                f"{_error_detail(response)}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderUnavailableError(f"Ollama lieferte kein JSON auf {path}.") from exc
        if not isinstance(data, dict):
            raise ProviderUnavailableError(f"Unerwartete Ollama-Antwort auf {path}.")
        return data


def _error_detail(response: httpx.Response) -> str:
    """Ollama meldet Fehler als {"error": "..."} — z. B. 'model "x" not found'."""
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(body, dict) and isinstance(body.get("error"), str):
        return body["error"][:200]
    return str(body)[:200]


class OllamaEmbeddings(EmbeddingProvider):
    """Embeddings eines lokalen Modells (Standard: bge-m3, mehrsprachig).

    Die Dimension hängt vom Modell ab und wird beim ersten Aufruf gemerkt —
    so muss niemand sie per Hand konfigurieren.
    """

    def __init__(self, client: OllamaClient, model: str) -> None:
        self._client = client
        self._model = model
        self._dimension: int | None = None

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self.embed(["dimension probe"])
        assert self._dimension is not None
        return self._dimension

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        started = time.perf_counter()
        data = self._client.post("/api/embed", {"model": self._model, "input": texts})
        vectors = data.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            got = len(vectors) if isinstance(vectors, list) else "keine"
            raise ProviderUnavailableError(
                f"Ollama lieferte {got} Embeddings für {len(texts)} Texte."
            )
        dimensions = {len(v) for v in vectors}
        if len(dimensions) != 1 or 0 in dimensions:
            raise ProviderUnavailableError("Ollama lieferte Embeddings uneinheitlicher Länge.")
        dimension = dimensions.pop()
        if self._dimension is not None and dimension != self._dimension:
            # Modell wurde im laufenden Betrieb getauscht → Index wäre inkonsistent.
            raise ProviderUnavailableError(
                f"Embedding-Dimension wechselte von {self._dimension} auf {dimension}."
            )
        self._dimension = dimension
        logger.info(
            "embeddings[ollama:%s]: %d Texte, %d Tokens, %.0f ms",
            self._model, len(texts), data.get("prompt_eval_count", 0),
            (time.perf_counter() - started) * 1000,
        )
        return [[float(x) for x in vector] for vector in vectors]


class OllamaChat(LLMProvider):
    """Chat mit einem lokalen Modell (Standard: qwen2.5:7b), niedrige Temperatur.

    Gleicher Prompt wie bei OpenAI (PromptBuilder) — Grounding-Regeln und
    Injection-Schutz gelten unverändert. Kosten pro Token: 0 (nur Hardware).
    """

    def __init__(self, client: OllamaClient, model: str, temperature: float = 0.1) -> None:
        self._client = client
        self._model = model
        self._temperature = temperature

    @property
    def model(self) -> str:
        return self._model

    def complete(self, messages: list[dict[str, str]]) -> LLMResponse:
        started = time.perf_counter()
        data = self._client.post(
            "/api/chat",
            {
                "model": self._model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": self._temperature},
            },
        )
        message = data.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderUnavailableError("Ollama-Antwort ohne message.content.")
        prompt_tokens = int(data.get("prompt_eval_count") or 0)
        completion_tokens = int(data.get("eval_count") or 0)
        logger.info(
            "chat[ollama:%s]: %d prompt + %d completion Tokens, %.0f ms",
            self._model, prompt_tokens, completion_tokens,
            (time.perf_counter() - started) * 1000,
        )
        return LLMResponse(
            text=message["content"],
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

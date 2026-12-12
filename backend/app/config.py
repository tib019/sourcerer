"""Konfiguration aus Env-Variablen — Keys ausschließlich server-seitig (NOTES §5)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _split_origins(raw: str) -> list[str]:
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


# Retrieval-Mindest-Score (Cosine) — NUR ein Rausch-Floor, kein Relevanz-Urteil.
# Empirie (scripts/calibrate_min_score.py + Produktions-Incident, ADR-004):
# Toy-Golden-Set trennte sauber (0.21 vs 0.39 -> 0.30), aber echte Kurz-Queries
# brachen das: in-source "Ideologie" top1=0.12, "Stufe 1" (cross-lingual)=0.21,
# waehrend out-of-source Fragen bis 0.21 scoren. KEIN Skalarwert trennt beides ->
# Threshold filtert nur noch Rauschen, Groundedness entscheidet der Prompt (LLM).
OPENAI_MIN_SCORE = 0.05
# Fake-Provider ist ein deterministischer Test-Stub mit eigener Score-Verteilung —
# bewusst NICHT kalibriert, nur ein Boden gegen Null-Treffer.
FAKE_MIN_SCORE = 0.05


@dataclass(frozen=True)
class Settings:
    providers: str = field(
        default_factory=lambda: os.environ.get("SOURCERER_PROVIDERS", "fake")
    )
    openai_api_key: str = field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    pinecone_api_key: str = field(
        default_factory=lambda: os.environ.get("PINECONE_API_KEY", "")
    )
    pinecone_index: str = field(
        default_factory=lambda: os.environ.get("PINECONE_INDEX", "sourcerer")
    )
    # Selbst gehostete Modelle (ADR-013) — nur relevant bei SOURCERER_PROVIDERS=ollama
    ollama_url: str = field(
        default_factory=lambda: os.environ.get("OLLAMA_URL", "http://localhost:11434")
    )
    ollama_chat_model: str = field(
        default_factory=lambda: os.environ.get("OLLAMA_CHAT_MODEL", "qwen2.5:7b")
    )
    ollama_embed_model: str = field(
        default_factory=lambda: os.environ.get("OLLAMA_EMBED_MODEL", "bge-m3")
    )
    supabase_url: str = field(default_factory=lambda: os.environ.get("SUPABASE_URL", ""))
    supabase_key: str = field(default_factory=lambda: os.environ.get("SUPABASE_KEY", ""))
    # Auth (ADR-011): "off" = Single-User-Demo/offline, "supabase" = OAuth via Supabase Auth
    auth: str = field(default_factory=lambda: os.environ.get("SOURCERER_AUTH", "off"))
    # Nur für Legacy-HS256-Projekte; leer = asymmetrische Keys über JWKS (empfohlen)
    supabase_jwt_secret: str = field(
        default_factory=lambda: os.environ.get("SUPABASE_JWT_SECRET", "")
    )
    chunk_size: int = field(
        default_factory=lambda: int(os.environ.get("SOURCERER_CHUNK_SIZE", "800"))
    )
    chunk_overlap: int = field(
        default_factory=lambda: int(os.environ.get("SOURCERER_CHUNK_OVERLAP", "120"))
    )
    top_k: int = field(default_factory=lambda: int(os.environ.get("SOURCERER_TOP_K", "6")))
    min_score_override: float | None = field(
        default_factory=lambda: (
            float(raw) if (raw := os.environ.get("SOURCERER_MIN_SCORE")) else None
        )
    )
    # Kostenpflichtige Aufrufe (Chat, Studio, Audio, Ingest) pro Nutzer und Stunde; 0 = aus
    rate_limit_per_hour: int = field(
        default_factory=lambda: int(os.environ.get("SOURCERER_RATE_LIMIT_PER_HOUR", "60"))
    )
    # Swagger/ReDoc/OpenAPI ausliefern? In Produktion "off": verrät die API-Oberfläche nicht.
    api_docs: str = field(default_factory=lambda: os.environ.get("SOURCERER_API_DOCS", "on"))
    max_upload_bytes: int = field(
        default_factory=lambda: int(
            os.environ.get("SOURCERER_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))
        )
    )
    cors_origins: list[str] = field(
        default_factory=lambda: _split_origins(
            os.environ.get("SOURCERER_CORS_ORIGINS", "http://localhost:3000")
        )
    )

    @property
    def min_score(self) -> float:
        if self.min_score_override is not None:
            return self.min_score_override
        # Echte Embedding-Modelle (OpenAI wie lokal) teilen die Lehre aus ADR-004:
        # die Schwelle ist nur ein Rausch-Floor.
        return FAKE_MIN_SCORE if self.providers == "fake" else OPENAI_MIN_SCORE

    def validate(self) -> None:
        if self.providers not in ("fake", "openai", "ollama"):
            raise ValueError("SOURCERER_PROVIDERS muss 'fake', 'openai' oder 'ollama' sein")
        if self.providers == "ollama":
            if not self.ollama_url.startswith(("http://", "https://")):
                raise ValueError("OLLAMA_URL muss mit http:// oder https:// beginnen")
            if not (self.ollama_chat_model and self.ollama_embed_model):
                raise ValueError("OLLAMA_CHAT_MODEL und OLLAMA_EMBED_MODEL dürfen nicht leer sein")
        if self.auth not in ("off", "supabase"):
            raise ValueError("SOURCERER_AUTH muss 'off' oder 'supabase' sein")
        if self.api_docs not in ("on", "off"):
            raise ValueError("SOURCERER_API_DOCS muss 'on' oder 'off' sein")
        if self.rate_limit_per_hour < 0:
            raise ValueError("SOURCERER_RATE_LIMIT_PER_HOUR darf nicht negativ sein")
        if self.auth == "supabase" and not self.supabase_url:
            raise ValueError("SOURCERER_AUTH=supabase braucht SUPABASE_URL (Issuer/JWKS)")
        if self.providers == "openai":
            missing = [
                name
                for name, value in (
                    ("OPENAI_API_KEY", self.openai_api_key),
                    ("PINECONE_API_KEY", self.pinecone_api_key),
                    ("SUPABASE_URL", self.supabase_url),
                    ("SUPABASE_KEY", self.supabase_key),
                )
                if not value
            ]
            if missing:
                raise ValueError(f"Fehlende Env-Variablen: {', '.join(missing)}")

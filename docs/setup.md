# Setup & Entwicklung

## In 30 Sekunden starten (ohne Keys)

```bash
# Backend (Terminal 1)
cd backend && python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt      # Windows | Unix: .venv/bin/pip
.venv\Scripts\python -m uvicorn app.main:app --port 8000

# Frontend (Terminal 2)
cd frontend && npm install && npm run dev               # → http://localhost:3000
```

Ohne Konfiguration läuft `SOURCERER_PROVIDERS=fake`: deterministische Provider für
Embeddings, LLM, TTS und Vektor-Store — der komplette Flow (Upload → zitierte
Antwort → Studio → Audio) funktioniert offline, ohne Keys, ohne Kosten.

## Mit echten Providern (openai-Modus)

`backend/.env` anlegen (Vorlage: `.env.example`) und `SOURCERER_PROVIDERS=openai`
setzen. Die Composition Root ([app/main.py](../backend/app/main.py)) wählt dann
OpenAI + Pinecone + Supabase.

## Selbst gehostet (ollama-Modus)

Komplett ohne Cloud-Keys, kein Request verlässt den Rechner ([ADR-013](adr/ADR-013-self-hosted-models-ollama.md)):

```bash
ollama pull qwen2.5:7b && ollama pull bge-m3      # einmalig, ~5 GB
SOURCERER_PROVIDERS=ollama uvicorn app.main:app --port 8000
```

Vektoren und Metadaten liegen in diesem Modus in-memory (Neustart = Daten weg).
Modelle vergleichen, auf demselben Golden-Set wie die Tests:

```bash
python scripts/compare_models.py ollama:qwen2.5:7b ollama:llama3.1:8b openai
```

## Per Docker

```bash
docker compose up --build      # Backend auf :8000, offline (Fake-Provider)
```

Mit `backend/.env` übernimmt Compose die Variablen; dasselbe Image läuft in CI und
beim Hoster ([ADR-012](adr/ADR-012-prebuilt-docker-image.md)).

## Env-Variablen (nur Namen — Werte gehören NIE ins Repo)

| Variable | Beschreibung |
|---|---|
| `SOURCERER_PROVIDERS` | `fake` (Default, offline), `openai` oder `ollama` (selbst gehostet) |
| `OLLAMA_URL` | Ollama-Server (Default `http://localhost:11434`) — nur ollama-Modus |
| `OLLAMA_CHAT_MODEL` / `OLLAMA_EMBED_MODEL` | lokale Modelle (Default `qwen2.5:7b` / `bge-m3`) |
| `OPENAI_API_KEY` | OpenAI (Chat GPT-4o, Embeddings, TTS) — nur openai-Modus |
| `PINECONE_API_KEY` | Pinecone-Vektor-Index — nur openai-Modus |
| `PINECONE_INDEX` | Indexname (Default `sourcerer`; dim 1536, metric cosine) |
| `SUPABASE_URL` | Supabase-Projekt-URL — nur openai-Modus |
| `SUPABASE_KEY` | Supabase **Service-Role-Key** (RLS aktiv, anon ist gesperrt) |
| `SOURCERER_CHUNK_SIZE` | Chunk-Größe in Tokens (Default 800) |
| `SOURCERER_CHUNK_OVERLAP` | Overlap in Tokens (Default 120 ≈ 15 %) |
| `SOURCERER_TOP_K` | Retrieval-Treffer pro Frage (Default 6) |
| `SOURCERER_MIN_SCORE` | Override für den Retrieval-Floor (Default siehe ADR-004) |
| `SOURCERER_MAX_UPLOAD_BYTES` | Upload-Limit (Default 10 MB) |
| `SOURCERER_CORS_ORIGINS` | erlaubte Frontend-Origins, kommagetrennt |
| `SOURCERER_RATE_LIMIT_PER_HOUR` | kostenpflichtige Aufrufe (Chat, Studio, Audio, Import) pro Nutzer und Stunde; Default 60, `0` = aus. Darüber → 429 mit `Retry-After` |
| `SOURCERER_API_DOCS` | `on` (Default) oder `off`: blendet `/docs`, `/redoc`, `/openapi.json` aus; in Produktion `off` |
| `SOURCERER_AUTH` | `off` (Default, Single-User-Demo) oder `supabase` (OAuth-Login Pflicht, [ADR-011](adr/ADR-011-oauth-supabase-auth.md)); braucht `SUPABASE_URL` |
| `SUPABASE_JWT_SECRET` | nur Legacy-HS256-Projekte; leer = Public Keys via JWKS (empfohlen) |
| `PORT` | Bind-Port des Backends (Railway injiziert; Default 8000) |
| `NEXT_PUBLIC_API_URL` | (Frontend) URL des Backends |
| `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY` | (Frontend) aktivieren den OAuth-Login; leer = Auth aus. Öffentliche Werte, kein Secret |
| `NEXT_PUBLIC_AUTH_PROVIDERS` | (Frontend) Login-Buttons, Default `github,google` |

## Mit OAuth-Login (lokal)

1. Supabase einrichten wie in [operations.md → OAuth](operations.md#oauth-supabase-auth)
   beschrieben, dabei `http://localhost:3000` als Redirect-URL eintragen.
2. Backend: `SOURCERER_AUTH=supabase` + `SUPABASE_URL` (läuft auch mit `providers=fake`).
3. Frontend: `NEXT_PUBLIC_SUPABASE_URL` + `NEXT_PUBLIC_SUPABASE_ANON_KEY` in `.env.local`.

## Tests ausführen

```bash
cd backend && .venv\Scripts\python -m pytest            # Unit + Mathe + Eval
cd backend && .venv\Scripts\python -m ruff check .      # Lint
cd frontend && npm run lint && npm test                 # Typecheck + Vitest
cd e2e && npx playwright test                           # startet beide Server selbst
```

Details zur Teststrategie: [testing.md](testing.md).

## Projektlayout

```
sourcerer/
  backend/app/
    ingest/       # TextExtractor (PDF/Text), Chunker, DocumentIngestor, WebPageFetcher (SSRF-Guard)
    rag/          # Retriever, PromptBuilder, CitationMapper, RAGPipeline, StudioService, AudioOverview
    providers/    # ABCs + Implementierungen: Embeddings, LLM, VectorStore, TTS (OpenAI, Ollama, Fake)
    repository.py / repository_supabase.py   # Metadaten: Interface + InMemory/Supabase
    main.py       # FastAPI + Composition Root (die EINE Stelle, die komponiert)
  backend/tests/  # unit/ · math/ · eval/ (Groundedness-Golden-Set)
  backend/scripts/  # calibrate_min_score.py, compare_models.py (Modellvergleich)
  frontend/src/   # app/ (Page), components/, lib/ (api, types, validation, mermaid)
  e2e/            # Playwright (startet Backend fake + Frontend selbst)
  docs/           # dieses Verzeichnis: ADRs, Diagramme, Referenzen
```

# API-Referenz

Vollständige Referenz aller Endpoints. Interaktiv: `/docs` (Swagger UI) auf dem
laufenden Backend, sofern `SOURCERER_API_DOCS=on` (Default; in Produktion `off`). Alle Fehler haben die Form `{"detail": "<Meldung>"}`.

**Auth ([ADR-011](adr/ADR-011-oauth-supabase-auth.md)):** Bei `SOURCERER_AUTH=supabase`
braucht jeder Endpoint außer `/health` den Header
`Authorization: Bearer <Supabase-Access-Token>`. Notebooks gehören dem Nutzer, der sie
anlegt. Fremde Notebook-IDs verhalten sich wie unbekannte IDs (404). Bei
`SOURCERER_AUTH=off` (Default) entfällt der Header.

**Security-Header:** Jede Antwort trägt `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` und
(außer `/docs`, `/redoc`) `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`.

## Fehlercodes (überall gleich gemappt)

| Code | Bedeutung | Ausgelöst durch |
|---|---|---|
| 401 | `AuthenticationError` | Token fehlt, ist abgelaufen, falsch signiert, für ein anderes Projekt oder kein User-Token (Header `WWW-Authenticate: Bearer`) |
| 400 | `UnsupportedFileTypeError` / `UrlNotAllowedError` | unbekannter Dateityp · URL-Schema ≠ http/https oder Ziel im internen Netz (SSRF-Block, [ADR-009](adr/ADR-009-url-import-ssrf.md)) |
| 404 | `NotebookNotFoundError` / `DocumentNotFoundError` | unbekannte Notebook-/Dokument-ID (auch: Dokument gehört zu anderem Notebook) |
| 413 | `FileTooLargeError` | Upload über dem Limit (Default 10 MB) |
| 429 | `RateLimitExceededError` | mehr als `SOURCERER_RATE_LIMIT_PER_HOUR` kostenpflichtige Aufrufe pro Nutzer in einer Stunde (Upload, Text, URL, Chat, alle Studio-Endpunkte, Audio). Header `Retry-After` in Sekunden. Fremde Notebook-IDs (404) zählen nicht |
| 422 | `EmptyDocumentError` / `UrlFetchFailedError` | kein extrahierbarer Text · leeres Notebook für Generatoren · URL: HTTP-Fehler, falscher Content-Type, > 5 MB |
| 502 | `GenerationError` | LLM lieferte kein schema-konformes JSON (Studio) |
| 503 | `ProviderUnavailableError` | Modell-Server (Ollama) nicht erreichbar, Modell nicht geladen oder Antwort unbrauchbar ([ADR-013](adr/ADR-013-self-hosted-models-ollama.md)) |

## Notebooks

| Methode + Pfad | Request | Response |
|---|---|---|
| `POST /notebooks` | `{"name": str}` | `201 {"id", "name"}`, gehört dem aufrufenden Nutzer |
| `GET /notebooks` | – | `200 [{"id", "name"}]`, nur eigene |
| `DELETE /notebooks/{id}` | – | `204` — löscht Metadaten (FK CASCADE) **und** Vektor-Namespace |
| `POST /notebooks/{id}/reset` | – | `204` — alle Quellen weg, Notebook bleibt |

## Quellen (Dokumente)

| Methode + Pfad | Request | Response |
|---|---|---|
| `POST /notebooks/{id}/documents` | multipart `file` (PDF/TXT/MD) | `201 DocumentResponse` |
| `POST /notebooks/{id}/documents/text` | `{"name": str, "text": str}` | `201 DocumentResponse` |
| `POST /notebooks/{id}/documents/url` | `{"url": str}` | `201 DocumentResponse` (mit `source_url`) — Schutzmaßnahmen siehe [ADR-009](adr/ADR-009-url-import-ssrf.md) |
| `GET /notebooks/{id}/documents` | – | `200 [DocumentResponse]` |
| `DELETE /notebooks/{id}/documents/{doc_id}` | – | `204` — löscht Vektoren **dieses** Dokuments (Namespace bleibt) + DB-Zeilen |

`DocumentResponse = {"id", "name", "media_type", "page_count", "chunk_count", "source_url"?}`

## Chat

| Methode + Pfad | Request | Response |
|---|---|---|
| `POST /notebooks/{id}/chat` | `{"question": str}` | `200 {"answer": str, "citations": [Citation]}` |

`Citation = {"n", "document_id", "document_name", "chunk_index", "page", "text"}` —
`[n]`-Marker im Antworttext verweisen auf diese Liste ([ADR-005](adr/ADR-005-citation-format.md)).
Ohne belastbare Quelle antwortet das System exakt `"Dazu steht nichts in den Quellen."`
mit leerer Zitatliste.

## Studio-Generatoren (alle gegroundet, leeres Notebook → 422 ohne LLM-Call)

| Methode + Pfad | Response |
|---|---|
| `POST /notebooks/{id}/suggested-questions` | `{"questions": [str]}` (3–4) |
| `POST /notebooks/{id}/report` | `{"title", "sections": [{"heading", "content", "citations": [int]}], "sources": [Citation]}` |
| `POST /notebooks/{id}/flashcards` | `{"cards": [{"front", "back", "citation"?}], "sources": [Citation]}` (8–12) |
| `POST /notebooks/{id}/quiz` | `{"questions": [{"question", "options": [str], "answer_index", "citation"?}], "sources": [Citation]}` |
| `POST /notebooks/{id}/mindmap` | `{"mermaid": str}` — serverseitig gebaut und bereinigt ([ADR-010](adr/ADR-010-mindmap-fallback.md)) |

`citations`/`citation` sind Quellen-Nummern und verweisen in die `sources`-Liste —
ungültige Referenzen werden serverseitig verworfen.

## Audio

| Methode + Pfad | Response |
|---|---|
| `POST /notebooks/{id}/audio-overview` | `{"summary": str, "media_type": "audio/mpeg"\|"audio/wav", "audio_base64": str}` |

## Sonstiges

| Methode + Pfad | Response |
|---|---|
| `GET /health` | `{"status": "ok", "providers": "fake"\|"openai"\|"ollama", "auth": "off"\|"supabase"}`, öffentlich |
| `GET /me` | `{"auth", "id", "email", "name", "avatar_url"}` aus dem verifizierten Token (`id: null` bei Auth aus) |

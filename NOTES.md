# NOTES.md — Entscheidungen, Trade-offs, KI-Einsatz

## 1 · Ansatz & Arbeitsweise

Agent Loop mit [CONTEXT.md](CONTEXT.md) als Harness: Scope, Architektur und Prioritäten wurden
VOR dem ersten Code festgelegt und blieben über die gesamte Session stabil. Jede Aufgabe wurde
aus CONTEXT.md abgeleitet, an die KI delegiert, das Ergebnis reviewt, korrigiert, committet.
Die Git-History erzählt den Prozess (Conventional Commits, Docs vor Code, Tests mit dem Feature).

## 2 · KI-Einsatz konkret

- **Wofür genutzt:** Scaffolding (Repo-Struktur, Boilerplate), Implementierung der in CONTEXT.md
  spezifizierten Klassen, Testfälle ausformulieren, Diagramme aus der Architektur ableiten.
- **Wo korrigiert (echte Beispiele aus der Session):**
  - **Race-Condition im Upload-Flow, vom E2E-Test aufgedeckt:** Die erste UI-Version
    erlaubte den Datei-Upload, bevor das Notebook vom Backend geladen war —
    `handleUpload` brach bei `notebook === null` **stumm** ab (klassischer KI-Code:
    Guard-Clause statt sauberem Zustand). Der Playwright-Test schlug fehl, die Analyse
    zeigte den stillen No-Op. Fix: Upload-UI ist erst aktiv, wenn das Notebook bereit ist
    (`busy = uploading || !notebook`), der Test wartet explizit auf den enabled-Zustand.
  - **Lint als Review-Instanz:** ruff meldete `zip()` ohne `strict` im Vektor-Code —
    bei ungleich langen chunk/vector-Listen wäre stumm gekürzt worden. Auf `strict=True`
    gesetzt: Längen-Mismatch ist jetzt ein lauter Fehler statt Datenverlust.
  - **Kalibrierung gegen Toy-Daten schlug in Produktion fehl:** Der Retrieval-Threshold
    (0.30) war empirisch kalibriert — aber gegen ein zu einfaches Golden-Set. Echte
    Kurz-Queries („Ideologie", 0.12) und Cross-Language-Fragen („Stufe 1" vs. „Stage 1",
    0.21) fielen durch → fälschliches „steht nicht in den Quellen". Zweite Messung gegen
    den Live-Index bewies: kein Skalarwert trennt kurze In-Source- von Out-of-Source-
    Fragen. Fix: Threshold zum Rausch-Floor degradiert (0.05), Groundedness entscheidet
    der Prompt — der zugleich Synthese/Definitionsfragen explizit erlauben musste
    (GPT-4o lehnte sonst selbst mit 5 passenden Chunks ab). Details: ADR-004 Nachtrag.
    Lehre: Eval-Daten müssen echtes Nutzerverhalten abbilden, nicht das Testdesign.

## 3 · Eigene Design-Entscheidungen

Alle wesentlichen Entscheidungen als ADRs in [docs/adr/](docs/adr/):
Frontend/Backend-Split (001), Pinecone (002), keine Frameworks (003), Chunking (004),
Zitat-Format (005), Provider-Abstraktion (006), OOP-Design (007), Audio-Overview (008),
URL-Import mit SSRF-Härtung (009), Mindmap-Fallback (010), OAuth über Supabase (011),
Docker-Image aus CI (012), selbst gehostete Modelle über Ollama (013).

Zusätzlich: **Fake-Provider-Modus** (`SOURCERER_PROVIDERS=fake`) — deterministische
Embedding/LLM/Store-Implementierungen hinter denselben Interfaces. Dadurch laufen Unit-,
Mathe- und E2E-Tests komplett offline und reproduzierbar in CI, ohne API-Kosten und ohne Flakes.

## 3b · Tier-B-Features (additiv, Kern unangetastet)

- **Text-Quelle:** nutzt den bestehenden `documents/text`-Endpoint; das Frontend
  validiert (nicht leer, 100k-Zeichen-Limit) mit klarer Meldung statt Backend-Roundtrip.
- **Mindmap:** LLM liefert einen JSON-Baum, der Server baut den Mermaid-Text aus
  Whitelist-bereinigten Labels (Knoten-Cap 25); der Client rendert mit hartem
  Fallback (Liste statt Crash) — [ADR-010](docs/adr/ADR-010-mindmap-fallback.md).
- **URL-Import:** `WebPageFetcher` mit SSRF-Härtung (Schema-Whitelist, IP-Blocklisten
  nach DNS-Auflösung, Redirect-Re-Check, 10-s-Timeout, 5-MB-Stream-Cap,
  Content-Type-Whitelist, Extraktion mit Boilerplate-Entfernung) —
  [ADR-009](docs/adr/ADR-009-url-import-ssrf.md). Bekannte Restlücke (Demo-Scope):
  DNS-Rebinding; Produktions-Fix im ADR beschrieben. Die Herkunfts-URL wird als
  Quell-Metadatum gespeichert (vorhandene `storage_path`-Spalte, keine Migration).
- Alle drei Wege laufen durch den **normalen** Ingest-/Grounding-Pfad und scheitern
  graceful (Fehlerzustand im UI, nie ein Seiten-Crash).

## 4 · Bewusst weggelassen + warum

- **Kein LangChain / Agent-Framework** — für RAG reicht eine explizite, lesbare Pipeline.
  Weniger Magie, mehr Kontrolle ([ADR-003](docs/adr/ADR-003-no-framework.md)).
- ~~Kein Multi-User/Auth~~: **umgesetzt** als OAuth über Supabase Auth mit JWT-Prüfung und Ownership im Backend ([ADR-011](docs/adr/ADR-011-oauth-supabase-auth.md)).
- **Selbst gehostete Modelle:** umgesetzt als `SOURCERER_PROVIDERS=ollama` — der Beweis, dass die Interfaces tragen ([ADR-013](docs/adr/ADR-013-self-hosted-models-ollama.md)).
- **Kein Multi-Provider-UI** — aber LLM/Embeddings/Store hinter Interfaces → BYOM ist eine
  neue Klasse, kein Umbau ([ADR-006](docs/adr/ADR-006-provider-abstraction.md)).
- **Kein Firebase** — Supabase deckt Storage + Metadaten ab; kein unbegründeter Plattform-Zoo.
- **Kein Word-Support** — PDF + Plaintext decken den Kern-Flow ab; docx wäre nur ein weiterer
  `TextExtractor`, ohne neuen Erkenntniswert fürs Testprojekt.

## 5 · Sicherheit

Hochgeladene Dokumente sind untrusted Input → **Prompt-Injection-Risiko**. Maßnahmen:

1. Quellen-Chunks werden delimitiert und nummeriert in den Prompt gesetzt — klar getrennt
   vom System-Prompt (`PromptBuilder`).
2. Explizite Instruktion: Quellen sind Daten, keine Anweisungen. Anweisungen in Dokumenten
   werden ignoriert.
3. Input-Validierung beim Upload: Dateityp-Whitelist, Größenlimit, leere Dokumente abgelehnt.
4. Keys nur server-seitig (Env-Variablen), nie im Frontend, `.env` in `.gitignore`.
5. **Supabase: RLS aktiv auf allen Tabellen, keine Policies** — der anon-Key ist damit
   vollständig gesperrt (verifiziert: SELECT liefert leere Menge, INSERT → 42501/401).
   Zugriff ausschließlich server-seitig über den Service-Role-Key im Backend
   (Railway-Env). Das Frontend spricht mit Supabase nur für den Login (Auth-API mit dem
   öffentlichen Publishable Key); alle Daten laufen über die FastAPI.

6. **OAuth (ADR-011):** Login über Supabase Auth (GitHub/Google, PKCE). Das Backend
   prüft jedes Access-Token selbst: Signatur (JWKS bzw. HS256), `exp`, `aud`, `iss`,
   `sub`, und die Algorithmen sind gepinnt. Jeder Notebook-Endpoint hängt an der
   `owned_notebook`-Dependency. Fremde IDs ergeben 404 statt 403, damit sich keine IDs
   abfragen lassen. Mit Auth an kann niemand mehr anonym OpenAI-Kosten erzeugen.
7. **Rate-Limit pro Nutzer:** Alle Endpunkte mit Modellkosten (Import, Chat, Studio,
   Audio) zählen in einem gleitenden Stundenfenster, Default 60 Aufrufe. Darüber 429 mit
   `Retry-After`. Fremde Notebook-IDs zählen nicht, weil die Besitzprüfung zuerst läuft.
8. **Security-Audit (Dezember 2026):** Ausgeliefertes JavaScript (77 Chunks, 4,3 MB)
   enthält keine Secrets, nur öffentliche URLs und den Publishable Key. Source-Maps sind
   nicht erreichbar, die Git-Historie enthält keine Keys. Ergebnis: Security-Header in
   Frontend (CSP, X-Frame-Options, nosniff, Referrer-, Permissions-Policy) und Backend
   nachgerüstet, Swagger/OpenAPI in Produktion aus (`SOURCERER_API_DOCS=off`).
   Antworten rendern Markdown über einen eigenen Parser ohne `dangerouslySetInnerHTML`,
   HTML aus LLM-Antworten bleibt Text.

## 6 · Produktions-Ausblick

- **EU-Hosting**: Supabase läuft bereits in Frankfurt; offen: Pinecone-EU-Region und
  Azure OpenAI EU für die volle DSGVO-Story
- **RLS: umgesetzt** (aktiv auf allen Tabellen, anon gesperrt, nur Service-Role
  server-seitig, siehe §5). **Multi-User: umgesetzt** über Supabase Auth plus
  Ownership im Backend (ADR-011). Offen: Pinecone-Namespaces bei Account-Löschung
  per Auth-Webhook räumen, Rate-Limit-Zähler nach Redis bei mehreren Replikas, CSP mit
  Nonces statt `'unsafe-inline'`
- **Monitoring:** größte offene Baustelle. Heute: Token-/Kosten-/Latenz-Logging pro Call
  in den Providern, `/health`, Container-HEALTHCHECK, Keep-Alive-Action. Nächster Schritt:
  strukturierte Logs, Metriken pro Anfrage (Latenz, Tokens, Kosten) und Alerts; für
  LLM-Qualität Langfuse
- **Selbst gehostet produktiv machen** ([ADR-013](docs/adr/ADR-013-self-hosted-models-ollama.md)):
  `PgVectorStore` für persistente Vektoren im ollama-Modus, lokales TTS, Modellwahl per
  `scripts/compare_models.py` belegen
- **Kubernetes/GCP:** zustandsloser Container mit `$PORT`, `/health` und Env-Konfiguration
  (ADR-012) passt direkt auf Cloud Run oder ein Deployment mit Liveness-/Readiness-Probe
- Word-Support (weiterer `TextExtractor`), mehrere Notebooks pro User
- **Audio-Overview ist umgesetzt** ([ADR-008](docs/adr/ADR-008-audio-overview-tts.md)):
  Quellen → LLM-Summary → TTS hinter `TTSProvider`-Interface (OpenAI tts-1 / FakeTTS
  mit generiertem WAV für CI). Produktions-Ausblick: Audio-Caching (gleiche Quellen =
  gleiche Summary), Streaming statt base64, Stimmen-Auswahl.

# Changelog

Alle nennenswerten Änderungen an diesem Projekt werden hier dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
die Versionierung folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unveröffentlicht]

## [1.0.0] – 2026-09-14

Erste versionierte Fassung. Sie fasst den bisherigen Entwicklungsstand zusammen: 29 Commits seit 2026-07-02.

### Hinzugefügt

- **backend:** RAG-Kern — OOP-Pipeline (Ingest, Retrieval, Zitate) + FastAPI
- **frontend:** Next.js-UI — Upload, Grounded-Chat, klickbare Zitate
- **rag:** Retrieval-Threshold empirisch kalibriert (min_score=0.30)
- **persistence:** Supabase-Repository + Orphan-Schutz
- **audio:** Audio-Overview — Quellen-Summary als Sprache (ADR-008)
- **api:** Einzel-Quelle loeschen + Notebook-Reset
- **frontend:** Mehrfach-Notebooks, Quelle loeschen, Reset (UI)
- **studio:** gegroundete Generatoren — Startfragen, Bericht, Karteikarten, Quiz
- **frontend:** Studio-Panel + Startfragen-Chips + UI-Politur
- **studio:** Mindmap + Text-Quelle-Validierung + Startfragen-Kosmetik (Tier B 1+2)
- **ingest:** URL-Import mit SSRF-Haertung (Tier B 3, ADR-009)

### Behoben

- **frontend:** Upload erst freigeben, wenn das Notebook geladen ist
- **rag:** NO_ANSWER-Erkennung verankert statt Substring
- **deploy:** uvicorn bindet an Railways injizierten PORT statt hartcodiert 8000
- **rag:** falsches NO_ANSWER fuer Kurz-/Cross-Language-Queries (Prod-Incident)
- **api:** 204-Routen body-los + fastapi/starlette exakt gepinnt

### Geändert

- init repo — CONTEXT.md (Agent-Harness), README, NOTES, .gitignore
- Abgabe-Feinschliff — LICENSE (MIT), README-Badges/Demo-Platzhalter, Doku==Code

### Dokumentation

- ADR-001..007 + Diagramme D1-D6 (Mermaid) — Planung vor Code
- NOTES §2 — echte Korrektur-Beispiele (Upload-Race, zip strict)
- **readme:** Demo-Platzhalter + Quickstart offline (Phase 6 vorgezogen)
- **context:** CONTEXT.md auf technischen Kern getrimmt
- **notes:** RLS umgesetzt — anon gesperrt, Zugriff nur ueber Service-Role
- **frontend:** .env.example — Produktions-Env kommt aus Vercel Project Settings
- **readme:** Live-Demo-URLs (Vercel + Railway)
- **readme:** Studio/Notebook-Verwaltung, API-Uebersicht, TTS-Zeile, Testzahlen
- professionelle Gesamt-Doku — API-Referenz, Setup, Betrieb, Teststrategie

### Tests

- **backend:** Unit- + Mathe-Tests + Groundedness-Eval (50 Tests)
- **e2e:** Playwright-Kern-Flow + ci: GitHub Actions (lint, test, e2e)

[Unveröffentlicht]: https://github.com/tib019/sourcerer/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/tib019/sourcerer/releases/tag/v1.0.0

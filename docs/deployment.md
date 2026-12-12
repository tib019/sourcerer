# D6 · Deployment-Diagramm

```mermaid
flowchart TB
    subgraph GH["GitHub"]
        REPO[Repo tib019/sourcerer]
        CI["Actions: lint → alle Testebenen<br/>(rot = kein Merge)"]
        IMG["Docker-Workflow: Build + Smoke-Test<br/>(non-root, /health)"]
        GHCR[("GHCR<br/>sourcerer-backend:latest · :sha-…")]
        REPO --> CI
        CI -->|"grün auf main"| IMG
        IMG --> GHCR
    end

    subgraph Vercel
        FE["Next.js Frontend<br/>öffentliche Build-Werte: API-URL,<br/>Supabase-URL + Publishable Key"]
    end

    subgraph Railway
        BE["FastAPI im Docker-Container<br/>ENV: OPENAI_API_KEY, PINECONE_API_KEY,<br/>SUPABASE_URL, SUPABASE_KEY (nur server-seitig)<br/>SOURCERER_AUTH=supabase, API_DOCS=off"]
    end

    subgraph Managed["Managed Services"]
        PC[("Pinecone")]
        SB[("Supabase")]
        OAI["OpenAI API"]
    end

    CLI["Manueller Deploy nach grüner CI:<br/>Vercel-Datei-Deploy · Railway-Redeploy"]
    CI -.->|"Gate: erst grün, dann deployen"| CLI
    CLI --> FE
    CLI --> BE
    GHCR -- "Image-Pull :latest (ADR-012)" --> BE
    Browser((Browser)) -- HTTPS --> FE
    FE -- "HTTPS REST" --> BE
    BE --> PC
    BE --> SB
    BE --> OAI
```

- **Secrets** liegen ausschließlich in Railway-Env-Variablen (server-seitig). Das
  Frontend kennt nur öffentliche Werte: API-URL, Supabase-URL und den Publishable Key
  (durch RLS ohne Policies wirkungslos gegen die Tabellen).
- **CORS:** Backend erlaubt genau den Vercel-Origin.
- **CI-Gate:** Lint + alle Testebenen (unit, math, eval, TS-unit, E2E) laufen bei jedem
  Push. Deploys erfolgen manuell per CLI (`railway up`, `vercel deploy --prod`) —
  Regel: nur bei grünem `main`.
- **Fertiges Image** ([ADR-012](adr/ADR-012-prebuilt-docker-image.md)): Nach grüner CI
  auf `main` baut ein eigener Workflow das Backend-Image, testet den Container
  (Start, `/health`, läuft nicht als root) und pusht es nach GHCR. Hoster ziehen nur
  noch das Image; mit gesetztem Secret `RENDER_DEPLOY_HOOK_URL` deployt Render
  automatisch genau den `sha`-Tag. Details: [operations.md](operations.md).
- **Keep-Alive:** Eine Action fragt täglich Supabase an und prüft `/health`,
  damit das Free-Projekt nicht pausiert.

## Produktionsstand (Dezember 2026)

| Teil | Quelle | Wie aktualisieren |
|---|---|---|
| Backend (Railway) | Docker-Image `ghcr.io/tib019/sourcerer-backend:latest` | Nach grüner CI auf `main` baut der Image-Workflow `:latest`; Railway holt es erst beim **Redeploy** des Service (Dashboard oder Railway-MCP `redeploy`). Ein Push allein startet keinen neuen Container. |
| Frontend (Vercel) | Datei-Deploy (Projekt ist nicht mit Git verbunden) | `vercel deploy --prod` aus `frontend/`. Die öffentlichen `NEXT_PUBLIC_*`-Werte liegen in einer `.env.production`, die nur beim Deploy mitgeschickt und nicht committet wird. |
| Datenbank (Supabase) | Free-Plan, eu-central-1 | Keep-Alive-Action fragt täglich an, sonst pausiert das Projekt nach 7 Tagen. |

**Produktions-Variablen (Railway):** `SOURCERER_PROVIDERS=openai`,
`SOURCERER_AUTH=supabase`, `SOURCERER_API_DOCS=off`,
`SOURCERER_RATE_LIMIT_PER_HOUR=60`, `SOURCERER_CORS_ORIGINS=https://sourcerer-two.vercel.app`
sowie die Secrets (OpenAI, Pinecone, Supabase-Service-Role).

**Härtung:**

- Login nur per GitHub-OAuth über Supabase; das Backend prüft jedes Token über JWKS.
- Rate-Limit pro Nutzer auf alle Endpunkte, die Modellkosten erzeugen (429 +
  `Retry-After`). Der Zähler liegt im Speicher und reicht für eine Replika; bei mehreren
  Instanzen gehört er nach Redis.
- Security-Header in beiden Schichten. Frontend: CSP (`connect-src` nur API und Supabase,
  `frame-ancestors 'none'`, `object-src 'none'`), `X-Frame-Options`, `nosniff`,
  `Referrer-Policy`, `Permissions-Policy`, kein `X-Powered-By`. Backend: siehe
  [api-reference.md](api-reference.md).
- Keine Source-Maps in Produktion; das ausgelieferte JavaScript enthält keine Secrets
  (geprüft per Volltextsuche über alle Chunks).

**Offene Restrisiken:** Jeder GitHub-Account kann sich registrieren (gedeckelt durch das
Rate-Limit). Der Email-Provider in Supabase sollte deaktiviert werden, solange nur GitHub
genutzt wird. `script-src 'unsafe-inline'` bleibt nötig, bis Next.js mit Nonces
ausgeliefert wird.

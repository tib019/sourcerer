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
        FE["Next.js Frontend<br/>ENV: NEXT_PUBLIC_API_URL"]
    end

    subgraph Railway
        BE["FastAPI im Docker-Container<br/>ENV: OPENAI_API_KEY, PINECONE_API_KEY,<br/>SUPABASE_URL, SUPABASE_KEY (nur server-seitig)"]
    end

    subgraph Managed["Managed Services"]
        PC[("Pinecone")]
        SB[("Supabase")]
        OAI["OpenAI API"]
    end

    CLI["Manueller Deploy nach grüner CI:<br/>vercel deploy --prod · railway up"]
    CI -.->|"Gate: erst grün, dann deployen"| CLI
    CLI --> FE
    CLI --> BE
    GHCR -. "Image-Pull (Railway/Render, ADR-012)" .-> BE
    Browser((Browser)) -- HTTPS --> FE
    FE -- "HTTPS REST" --> BE
    BE --> PC
    BE --> SB
    BE --> OAI
```

- **Secrets** liegen ausschließlich in Railway-Env-Variablen (server-seitig); das
  Frontend kennt nur die API-URL.
- **CORS:** Backend erlaubt genau den Vercel-Origin.
- **CI-Gate:** Lint + alle Testebenen (unit, math, eval, TS-unit, E2E) laufen bei jedem
  Push. Deploys erfolgen manuell per CLI (`railway up`, `vercel deploy --prod`) —
  Regel: nur bei grünem `main`.
- **Fertiges Image** ([ADR-012](adr/ADR-012-prebuilt-docker-image.md)): Nach grüner CI
  auf `main` baut ein eigener Workflow das Backend-Image, testet den Container
  (Start, `/health`, läuft nicht als root) und pusht es nach GHCR. Hoster ziehen nur
  noch das Image; mit gesetztem Secret `RENDER_DEPLOY_HOOK_URL` deployt Render
  automatisch genau den `sha`-Tag. Details: [operations.md](operations.md).
- **Keep-Alive:** Eine Action fragt alle 3 Tage Supabase an und prüft `/health`,
  damit das Free-Projekt nicht pausiert.

# Betrieb & Deployment

Live-Setup: Frontend auf **Vercel**, Backend als **Docker-Container auf Railway**,
Managed Services Pinecone (Vektor-Index) + Supabase (Postgres, Frankfurt/eu-central-1).
Diagramm: [deployment.md](deployment.md) (D6).

## Backend (Railway)

- **Image:** `backend/Dockerfile` (python:3.12-slim). Railway erkennt das Dockerfile
  automatisch; `railway up` aus `backend/` deployt.
- **Port:** Der Container bindet an `$PORT` (von Railway injiziert), Fallback 8000.
  Empfehlung: `PORT` als Service-Variable explizit setzen und den Domain-Target-Port
  darauf zeigen lassen — deterministisch statt Magic Detection.
- **Env-Variablen** (Service-Variablen, nie im Image): siehe Tabelle in
  [setup.md](setup.md); produktiv `SOURCERER_PROVIDERS=openai` + alle Keys.
- **CORS:** `SOURCERER_CORS_ORIGINS` exakt auf die Vercel-Produktions-Domain(s)
  setzen — Änderungen greifen erst mit einem Redeploy.
- **Health-Check:** `GET /health` → `{"status": "ok", "providers": "openai", "auth": "supabase"}`.

## Backend als fertiges Image (GHCR → Render/Railway/…)

[ADR-012](adr/ADR-012-prebuilt-docker-image.md): CI baut das Image nach jeder grünen
CI auf `main` und pusht `ghcr.io/tib019/sourcerer-backend:latest` + `:sha-<commit>`.

- **Einmalig:** GitHub → Profil → *Packages* → `sourcerer-backend` → *Package settings*
  → Visibility **Public**. Sonst braucht der Hoster Registry-Credentials.
- **Render:** *New → Blueprint →* dieses Repo. `render.yaml` legt den Service an
  (Frankfurt, `/health`) und fragt die Secrets ab. Danach die *Deploy Hook URL* des
  Service als GitHub-Secret `RENDER_DEPLOY_HOOK_URL` speichern, dann deployt jeder
  grüne `main`-Build automatisch genau seinen `sha`-Tag.
- **Railway:** Service → *Settings → Source → Docker Image* →
  `ghcr.io/tib019/sourcerer-backend:latest`. Neues Image per *Redeploy*.
- **Rollback:** einen älteren Tag `:sha-<commit>` deployen.
- **Lokal:** `docker compose up --build` (Offline-Modus ohne `.env`).

## Frontend (Vercel)

- Projekt-Root ist `frontend/`; Deploy per `vercel deploy --prod`.
- **`NEXT_PUBLIC_API_URL`** als Environment-Variable in den Project Settings
  (Production) — wird zur **Build-Zeit** eingebacken; nach Änderung neu deployen.
  Es ist der einzige `NEXT_PUBLIC_`-Wert des Projekts (öffentliche URL, kein Secret).

## Datenhaltung

- **Supabase:** Tabellen `notebooks` / `documents` / `chunks` (Schema:
  [er-diagram.md](er-diagram.md)); FK `ON DELETE CASCADE`. **RLS ist aktiv ohne
  Policies** — der anon-Key ist vollständig gesperrt, das Backend nutzt den
  Service-Role-Key (nur server-seitig).
- **Pinecone:** Index dim 1536 / metric cosine (text-embedding-3-small);
  **Namespace = Notebook-ID** → Quellen sind pro Notebook isoliert, Löschen räumt
  den Namespace bzw. per Metadaten-Filter einzelne Dokumente.
- Notebooks überleben Container-Neustarts (Metadaten in Supabase, Vektoren in
  Pinecone; der Prozess hält keinen Zustand).

## OAuth (Supabase Auth)

Einmalige Einrichtung ([ADR-011](adr/ADR-011-oauth-supabase-auth.md)):

1. **Migration** `backend/migrations/001_notebook_owner.sql` im Supabase-SQL-Editor
   ausführen (idempotent): `notebooks.owner_id` + Index.
2. **GitHub-OAuth-App** (GitHub → Settings → Developer settings → OAuth Apps):
   Callback-URL = `https://<projekt>.supabase.co/auth/v1/callback`. Client-ID und
   Secret in Supabase unter *Authentication → Sign In / Providers → GitHub* eintragen.
3. **Google** (Google Cloud Console → APIs & Services → Credentials → OAuth-Client
   „Web“): gleiche Callback-URL als *Authorized redirect URI*, dann Client-ID und
   Secret unter *Providers → Google* eintragen.
4. **URL Configuration** (Supabase → Authentication → URL Configuration):
   Site URL = `https://sourcerer-two.vercel.app`. Redirect URLs: Prod-Domain,
   `http://localhost:3000` und bei Bedarf `https://*-<team>.vercel.app` für Previews.
5. **Railway:** `SOURCERER_AUTH=supabase` setzen (`SUPABASE_URL` ist schon da).
   Ein JWT-Secret ist nur bei Legacy-HS256-Projekten nötig.
6. **Vercel:** `NEXT_PUBLIC_SUPABASE_URL` + `NEXT_PUBLIC_SUPABASE_ANON_KEY` (Publishable
   Key) setzen und **neu deployen**, weil die Werte zur Build-Zeit eingebacken werden.
7. **Smoke-Test:** `GET /health` → `"auth": "supabase"`, `GET /notebooks` ohne Token
   → 401, Login im Browser → eigenes Notebook erscheint.

Reihenfolge beim Umschalten: erst Migration (1), dann Backend (5), dann Frontend (6).
So existiert nie ein Frontend mit Login gegen ein Backend ohne `owner_id`-Spalte.

## Secrets-Regeln

Keys existieren nur in `backend/.env` (lokal, gitignored) und den Secret-Stores der
Plattformen (Railway-Variablen, Vercel Project Settings). Vor jedem Commit:
`git ls-files | grep -iE "env|token|secret"` darf nur `.env.example` zeigen.

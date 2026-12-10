# ADR-012: Backend als fertiges Docker-Image aus CI (GHCR) statt Build beim Hoster

**Status:** vorgeschlagen (Branch `claude/docker-ghcr-image`, noch nicht auf `main`)

## Kontext
Bisher baut der Hoster (Railway) das Image bei jedem Deploy selbst aus dem Dockerfile.
Das ist langsam und bindet uns an einen Anbieter. Ein Umzug, etwa zu Render, würde
dort wieder einen langsamen Build bedeuten. Außerdem landete beim Build die gesamte
lokale `.venv` im Build-Kontext.

## Entscheidung
1. **GitHub Actions baut das Image einmal** (`.github/workflows/docker.yml`), nachdem
   die CI auf `main` grün ist, startet es als Smoke-Test (`/health`, Non-Root) und
   pusht es nach **GHCR**: `ghcr.io/tib019/sourcerer-backend:latest` und `:sha-<commit>`.
2. **Hoster ziehen nur noch das fertige Image.** Render über `render.yaml`
   (`runtime: image`, Region Frankfurt). Railway, Fly.io und Koyeb können dasselbe Image
   ebenfalls deployen. Optional löst das Secret `RENDER_DEPLOY_HOOK_URL` den
   Render-Deploy mit genau dem neuen `sha`-Tag aus.
3. **Dockerfile gehärtet:** `.dockerignore` (kleiner Build-Kontext), eigene Schicht für
   die Abhängigkeiten (Cache), kein Root, `HEALTHCHECK`, `exec` für sauberes SIGTERM,
   Proxy-Header hinter dem Load Balancer.
4. Auf anderen Branches und in PRs wird nur gebaut und getestet, **nichts gepusht**.

## Alternativen
- **Build beim Hoster (Status quo):** einfach, aber langsam und an den Anbieter gebunden.
- **Docker Hub:** zusätzliches Konto und Token. GHCR läuft über das `GITHUB_TOKEN`
  ohne extra Secret.

## Konsequenzen
- **Plus:** Deploys dauern Sekunden statt Minuten. Ein Hoster-Wechsel ist reine
  Konfiguration, und Rollback heißt einen alten `sha`-Tag deployen. Was live läuft,
  ist genau das Image, das CI getestet hat.
- **Minus:** Das GHCR-Paket muss **öffentlich** sein, oder der Hoster braucht
  Registry-Credentials. Image-Services bei Render deployen nicht automatisch bei
  einem neuen Push, dafür gibt es den Deploy-Hook.

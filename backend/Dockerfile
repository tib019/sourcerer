# syntax=docker/dockerfile:1
# Sourcerer-Backend — wird in CI gebaut und nach GHCR gepusht (ADR-012).
# Hoster (Render/Railway/Fly/…) ziehen nur noch das fertige Image: kein Build beim Hoster.

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Abhängigkeiten in eigener Schicht: ändert sich nur app/, bleibt sie im Cache.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Kein Root im Container.
RUN useradd --create-home --uid 10001 app
COPY --chown=app:app app ./app
USER app

EXPOSE 8000

# Health-Check ohne curl (slim-Image hat keins) — nutzt Pythons urllib.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health', timeout=4)" || exit 1

# PORT wird von Railway/Render injiziert — respektieren, sonst Fallback 8000.
# exec: uvicorn wird PID 1 und bekommt SIGTERM direkt (sauberer Shutdown bei Redeploys).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]

# TenderPulse API + worker. Build context = repo root (needs scrapers/portals.yaml).
# Two targets: `api` (no browser, small) and `worker` (adds headless Chromium for GeM — see app/scrapers/gem_client.py).
FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    TZ=Asia/Kolkata \
    DOCUMENTS_DIR=/srv/data/documents

# Tesseract OCR (English + Hindi) for scanned tender PDFs — free, runs on this server.
RUN apt-get update     && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin     && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/apps/api
COPY apps/api/requirements.txt .
RUN pip install -r requirements.txt

COPY scrapers/portals.yaml /srv/scrapers/portals.yaml
COPY apps/api/ .
# /srv/data/documents: tender PDFs (a volume shared by api + worker; see docker-compose.prod.yml)
RUN useradd --create-home --uid 1001 app && mkdir -p /srv/data/documents && chown -R app /srv

# ---------------------------------------------------------------- worker (Celery + Beat + portal crawls)
FROM base AS worker
# Chromium and its system libraries (fonts, nss, ...). Run as root, then drop privileges.
RUN python -m playwright install --with-deps chromium && chown -R app /ms-playwright
USER app
CMD ["celery", "-A", "app.workers.celery_app", "worker", "--beat", "--loglevel=info", "--concurrency=2", "--schedule=/tmp/celerybeat-schedule"]

# ---------------------------------------------------------------- api (default target, last stage)
FROM base AS api
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# Migrations run on every start (safe: Alembic only applies what is missing).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips='*' --timeout-keep-alive 75"]

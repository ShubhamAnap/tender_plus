# TenderPulse API (FastAPI). Build context = repo root (needs scrapers/portals.yaml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Kolkata

WORKDIR /srv/apps/api
COPY apps/api/requirements.txt .
RUN pip install -r requirements.txt

COPY scrapers/portals.yaml /srv/scrapers/portals.yaml
COPY apps/api/ .

RUN useradd --create-home --uid 1001 app && chown -R app /srv
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# Migrations run on every start (safe: Alembic only applies what is missing).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips='*' --timeout-keep-alive 75"]

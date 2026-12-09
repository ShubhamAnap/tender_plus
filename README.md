# TenderPulse

Internal tender alert & analytics software for Enertech UPS.
The master plan is [TENDERPULSE_MASTER_PLAN.md](TENDERPULSE_MASTER_PLAN.md) (see also [CLAUDE.md](CLAUDE.md)).

> **Phase 0 status:** the full app runs end to end on **DEMO data** (every demo row has `is_demo = true`
> and a yellow "DEMO" label in the UI). Real scrapers arrive in Phase 1+.

## Prerequisites (Windows)

- Docker Desktop (running)
- Python 3.12 (`py -3.12`)
- Node.js 20+ and pnpm 9 (`npm install -g pnpm@9`)

## Ports

| Service | Host port | Notes |
|---|---|---|
| PostgreSQL 16 (docker) | **5434** | 5432/5433 are often taken by local installs |
| Redis (docker) | **6380** | |
| S3 (SeaweedFS, docker) | 9000 | MinIO images are no longer public |
| Mailpit SMTP / UI | 1025 / **http://localhost:8025** | all dev e-mails land here |
| API (FastAPI) | **http://localhost:8000** | docs at `/docs` |
| Web (Next.js) | **http://localhost:3200** | 3000/3100 are used by another local project |

## First run (PowerShell, from the repo root)

```powershell
Copy-Item .env.example .env            # then set JWT_SECRET and FERNET_KEY
docker compose up -d

# --- API (terminal 1) ---
cd apps/api
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m seed.demo                     # loads DEMO data (safe to re-run; it wipes old demo rows first)
uvicorn app.main:app --reload --port 8000 --timeout-keep-alive 75

# --- Web (terminal 2, repo root) ---
pnpm install
pnpm --filter web dev                   # http://localhost:3200
```

Demo logins (password for all: `Demo@12345`):

| Role | E-mail |
|---|---|
| admin | `admin@enertech.demo` |
| manager | `manager@enertech.demo` |
| analyst | `analyst@enertech.demo` |

Optional background workers (not needed for Phase 0 screens):

```powershell
cd apps/api; .\.venv\Scripts\Activate.ps1
celery -A app.workers.celery_app worker -l info -P solo     # Windows needs -P solo
celery -A app.workers.celery_app beat -l info
```

## Tests

```powershell
# API (uses the tenderpulse_test database in the docker Postgres)
cd apps/api; .\.venv\Scripts\Activate.ps1; pytest -q

# Web e2e (starts its own web server on :3210; the API must be running on :8000 with demo data)
pnpm --filter web exec playwright install chromium   # first time only
pnpm --filter web e2e
```

## Useful commands

```powershell
python -m seed.wipe_demo                 # (apps/api) remove all DEMO rows
pnpm gen:api                             # regenerate packages/api-client types from the running API
docker compose down                      # stop services (add -v to delete data volumes)
```

## Layout

```
apps/api        FastAPI + SQLAlchemy 2 + Alembic (Python 3.12)
apps/web        Next.js 15 App Router + Tailwind v4 + Radix/shadcn-style UI
packages/       api-client (generated TS types), ui-tokens (design tokens), config (tsconfig)
scrapers/       portals.yaml (spiders come in Phase 1+)
infra/          docker init scripts
```

# CLAUDE.md

The single source of truth for this project is **[TENDERPULSE_MASTER_PLAN.md](TENDERPULSE_MASTER_PLAN.md)**.
Read it fully before writing code. Build phase by phase (section 14), tick the checkboxes there,
and add entries to its Decision log (section 17) when decisions change.

Quick facts for this machine / repo:
- Windows + PowerShell. Docker Postgres is mapped to host port **5434** and the web app runs on **3200** (e2e 3210) (a local PostgreSQL 17 already uses 5432 and another project uses 5433).
- API: `apps/api` (Python 3.12, FastAPI). Web: `apps/web` (Next.js 15). Shared TS: `packages/*`.
- Demo data is always `is_demo = true`; wipe it with `python -m seed.wipe_demo` (from `apps/api`).
- Regenerate TS types after API changes: `pnpm gen:api` (API must be running on :8000).

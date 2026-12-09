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
| Mailpit SMTP / UI | 1025 / **http://localhost:8025** | all dev e-mails land here |
| API (FastAPI) | **http://localhost:8000** | docs at `/docs` |
| Web (Next.js) | **http://localhost:3200** | 3000/3100 are used by another local project |

## First run (PowerShell, from the repo root)

```powershell
Copy-Item .env.example .env            # 8 settings; the defaults work for local dev
docker compose up -d

# --- API (terminal 1) ---
cd apps/api
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m seed.demo                     # loads DEMO data (safe to re-run; it wipes old demo rows first)
uvicorn app.main:app --reload --reload-dir app --port 8000 --timeout-keep-alive 75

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

Optional background worker (scheduled alert e-mails and deadline reminders):

```powershell
cd apps/api; .\.venv\Scripts\Activate.ps1
celery -A app.workers.celery_app worker -l info -P solo     # Windows needs -P solo (and a separate beat)
celery -A app.workers.celery_app beat -l info
```

## Tests

```powershell
# API (uses the tenderpulse_test database in the docker Postgres)
cd apps/api; .\.venv\Scripts\Activate.ps1; pytest -q

# Web e2e: builds and serves a production build on :3210 (dev compiles are slow on Windows).
# The API must be running on :8000 with demo data. Flow: login > filter > open tender > track > create alert > export.
pnpm --filter web exec playwright install chromium   # first time only
pnpm --filter web e2e
# already have `pnpm --filter web exec next start -p 3210` running? reuse it:
$env:E2E_REUSE = "1"; pnpm --filter web e2e
```

The API test suite migrates and seeds its own `tenderpulse_test` database, so it never touches your dev data.
The Mailpit-dependent tests (share by e-mail, alert test e-mail) are skipped if Mailpit is not running.

## Alert channels

E-mail and in-app alerts are the core channels. **WhatsApp is optional and never blocks anything**:
if no provider is configured (Settings > Integrations) it is logged as `skipped`, and any WhatsApp
error is isolated (it runs last, inside its own DB savepoint) so e-mail and in-app delivery always go out.
Web push arrives in Phase 7.

## Deploy on Hostinger with Coolify

Production runs as one Coolify **Docker Compose** app ([docker-compose.prod.yml](docker-compose.prod.yml)) plus a
Coolify-managed **PostgreSQL** database. The app has four containers:

- `web`: Next.js, the only public container.
- `api`: FastAPI. It runs the database migrations when it starts.
- `worker`: scheduled alert e-mails and deadline reminders.
- `redis`: the internal job queue for `worker`.

The browser and the mobile app both reach the API at `https://<your-domain>/api`, so there is one domain, one API and one database.

1. **Server.** Hostinger VPS with the Coolify template, **India (Mumbai) location**: GeM only answers Indian IPs.
   At least 2 vCPU / 4 GB RAM (KVM 2 or higher).
2. **DNS.** Point an A record (e.g. `tenders.yourdomain.com`) at the VPS IP.
3. **Database.** Coolify → *New resource* → *PostgreSQL 16*. Start it, turn on *Scheduled backups*, and copy its
   **Postgres URL (internal)** (`postgres://…`). Paste it as-is.
4. **App.** Coolify → *New resource* → your Git repository → build pack **Docker Compose**,
   compose file `/docker-compose.prod.yml`.
   - Leave **Connect to Predefined Network** unticked. The compose file already puts `api` and `worker` on Coolify's network to reach the database.
   - On the `web` service, set the domain to `https://tenders.yourdomain.com:3000`. 3000 is the container port; Coolify issues the HTTPS certificate.
5. **Environment variables** (Coolify → app → *Environment Variables*). These are the only settings:

   | Name | Value |
   |---|---|
   | `DATABASE_URL` | the database's internal URL from step 3 |
   | `JWT_SECRET` | a random string of 32+ characters, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
   | `APP_URL` | `https://tenders.yourdomain.com` |
   | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` | from *Gmail sending* below |
   | `MAIL_FROM` | the Gmail address you authorised, e.g. `TenderPulse <tenders@yourdomain.com>` |

6. **Deploy.** The first build takes about 5 minutes.
7. **First admin.** Coolify → app → *Terminal* → container `api`:
   ```sh
   python -m seed.create_admin you@yourdomain.com "Your Name" "a-strong-password"
   ```
   Add the rest of the team from *Settings → Team & roles*.

   To show the team demo data first, run `python -m seed.demo` in the same terminal. Remove it before going live with `python -m seed.wipe_demo`: the demo accounts use a public password.

To redeploy, push to the branch and click *Redeploy*, or turn on Coolify's auto-deploy webhook.
The demo-login hint on the sign-in page only appears on `localhost`.

### Gmail sending (Google OAuth)

Alerts, reminders, invites and password resets are sent through the Gmail API. Nothing is stored except one refresh
token, and the only permission is "send e-mail". Do this once, on your own computer:

1. [Google Cloud console](https://console.cloud.google.com) → create a project (e.g. *TenderPulse*).
2. *APIs & Services → Library* → enable **Gmail API**.
3. *Google Auth Platform → Branding / Audience* (the OAuth consent screen):
   - Google Workspace account: choose **Internal**. No review, and tokens don't expire.
   - Personal @gmail.com: choose **External**, add yourself as a user, then click **Publish app**.
     In "Testing" mode Google expires the token after 7 days. On sign-in, the "app isn't verified" warning is
     expected for your own app: *Advanced → Continue*.
4. *Credentials → Create credentials → OAuth client ID* → type **Desktop app**. Copy the client ID and secret.
5. Put them in your local `.env` as `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`, then run:
   ```powershell
   cd apps/api; .\.venv\Scripts\python.exe -m seed.google_auth
   ```
   Sign in with the account the e-mails should come from. The script prints `GOOGLE_REFRESH_TOKEN=…`.
6. In Coolify, set all three `GOOGLE_*` values and a matching `MAIL_FROM`, then redeploy.
   Test it from *Settings → Integrations → Send test*.

Keep `GOOGLE_REFRESH_TOKEN` empty in your local `.env` and local mail keeps going to Mailpit.
Gmail's daily sending limit: about 2,000 for Workspace and 500 for personal accounts.

**Mobile app (same API, same database).** A native client sends the header `X-Client: mobile` with `/auth/login` and `/auth/refresh`.
It then receives `refresh_token` in the JSON body instead of a browser cookie, and sends it back in the body of `/auth/refresh`.

## Useful commands

```powershell
python -m seed.wipe_demo                 # (apps/api) remove all DEMO rows
python -m seed.create_admin <email> <name> <password>   # (apps/api) create or reset a real admin
python -m seed.google_auth               # (apps/api) one-time: get the Gmail refresh token
pnpm gen:api                             # regenerate packages/api-client types from the running API
docker compose down                      # stop local services (add -v to delete data volumes)
```

## Layout

```
apps/api        FastAPI + SQLAlchemy 2 + Alembic (Python 3.12)
apps/web        Next.js 15 App Router + Tailwind v4 + Radix/shadcn-style UI
packages/       api-client (generated TS types), ui-tokens (design tokens), config (tsconfig)
scrapers/       portals.yaml (spiders come in Phase 1+)
infra/          docker init scripts (local Postgres)
docker-compose.yml       local dev services (Postgres, Redis, Mailpit)
docker-compose.prod.yml  production stack for Coolify (web, api, worker, redis)
```

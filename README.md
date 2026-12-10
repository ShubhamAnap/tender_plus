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

## Live tenders: GeM (Phase 1)

The worker fetches **GeM** (bidplus.gem.gov.in) every 2 hours, and on **Sources → GeM → Run now**:

1. Searches GeM's public bid list once per keyword in **Settings → Keyword dictionary** and keeps only bids that
   match it (so edit the dictionary to change what is collected; negative keywords push bids down).
2. Reads each new bid's PDF for EMD, estimated value, turnover/experience, MSE/startup relaxation and the delivery state.
3. After the closing date, reads the public result page and saves every bidder with rank and price (L1, L2, …).
4. Closed/changed tenders are updated; a changed deadline/value/EMD becomes a corrigendum and the owner of a
   tracked tender is notified. Alert profiles then e-mail new matches (instant, or digests at 09:00 and 17:00 IST).

GeM shows a JavaScript browser check, so the worker uses a normal headless Chromium (only the worker image ships it).
It never solves CAPTCHAs or logs in, and stays at ≤1 request/second. Each run's log is under **Sources → Run history**.
Run one by hand (from `apps/api`): `python -m app.scrapers.run gem` (add `--pages 3 --details 10` for a quick test;
locally run `python -m playwright install chromium` once).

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
- `tenderpulse-redis`: the internal job queue for `worker` (unique name so no other project's Redis on Coolify's shared network can answer).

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

6. **Deploy.** The first build takes about 5 minutes.
7. **First admin.** Coolify → app → *Terminal* → container `api`:
   ```sh
   python -m seed.create_admin you@yourdomain.com "Your Name" "a-strong-password"
   ```
   Add the rest of the team from *Settings → Team & roles*.

   To show the team demo data first, run `python -m seed.demo` in the same terminal. Remove it before going live with `python -m seed.wipe_demo`: the demo accounts use a public password.

To redeploy, push to the branch and click *Redeploy*, or turn on Coolify's auto-deploy webhook.
The demo-login hint on the sign-in page only appears on `localhost`.

### E-mail: Connect Gmail (in the app)

Alerts, reminders, invites and password resets go out through the Gmail API. Set it up in the app as an admin:
**Settings → Integrations → E-mail → Connect Gmail**. The screen walks through it:

1. In [Google Cloud](https://console.cloud.google.com), create a project, then:
   - Enable the **Gmail API**.
   - On the consent screen, set the audience to **External** and click **Publish app**. Google Workspace can choose **Internal** instead.
     In "Testing" mode Google stops the connection after 7 days.
2. Go to *Clients → Create client → **Web application***. Under *Authorised redirect URIs*, paste the address the screen shows:
   `https://<your-domain>/api/settings/integrations/google/callback`.
3. Paste the client ID and secret into the screen and click **Connect Gmail**. Sign in with the account mail should come from.
   On the "app isn't verified" warning, choose *Advanced → Continue*; this is expected for your own app.
4. Click **Send test**.

Only the "send e-mail" permission is requested. The client secret and Google's token are stored encrypted in the database.
An SMTP server entered on the same screen takes priority over Gmail.
Gmail's daily sending limit is about 2,000 for Workspace and 500 for personal accounts.

**Mobile app (same API, same database).** A native client sends the header `X-Client: mobile` with `/auth/login` and `/auth/refresh`.
It then receives `refresh_token` in the JSON body instead of a browser cookie, and sends it back in the body of `/auth/refresh`.

## Useful commands

```powershell
python -m seed.wipe_demo                 # (apps/api) remove all DEMO rows
python -m seed.create_admin <email> <name> <password>   # (apps/api) create or reset a real admin
python -m app.scrapers.run gem           # (apps/api) fetch GeM now (tenders, bid PDFs, results)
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
docker-compose.prod.yml  production stack for Coolify (web, api, worker, tenderpulse-redis)
```

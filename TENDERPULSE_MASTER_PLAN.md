# TenderPulse — Tender Alert & Analytics Software
### Master build plan for Claude Code (VS Code). Put this file in the project root as `CLAUDE.md` (or keep it as `docs/MASTER_PLAN.md` and point `CLAUDE.md` to it).

> **For Claude:** this is the single source of truth. Read the whole file before writing code. Build **phase by phase** (section 14). At the end of every phase: run the app and the tests, update the checklist in section 14, and summarise what works and what doesn't. Never skip the verification step. Ask before adding any paid service.

---

## 1. Context

**Owner:** Enertech UPS (UPS, batteries, lithium/BESS, solar inverters, solar systems, power electronics).
**Problem:** Relevant government tenders are spread across GeM, CPPP, ~27 state NIC portals, agency websites (UPNEDA, JREDA, other State Nodal Agencies), PSU portals and private company sites. The team misses tenders, misses corrigenda/deadline changes, and has no history of who won what at which price.
**Goal:** An internal web app (later also mobile) that:
1. Collects tenders from every reachable source automatically, keeping the official link + a snapshot so data is verifiable.
2. Sends keyword-based email + in-app alerts (mobile push later). WhatsApp is an **optional, non-blocking** extra channel (see §7.11).
3. Shows tender documents, eligibility, EMD, tender value, deadlines and corrigendum history.
4. Tracks bids internally (pipeline from identified to won/lost).
5. Stores bid results: L1/L2/L3… rankings, bidder names, quoted prices, winner, awarded value.
6. Provides competitor analysis and historical price intelligence.
7. Has advanced filters, Excel export and a world-class dashboard UI.

**Fixed decisions:**
- Internal tool first (single organisation, multiple users with roles). Design the code so multi-tenant SaaS is possible later (`org_id` on all business tables).
- **CAPTCHAs are never solved automatically.** CAPTCHA-gated pages (CPPP AOC, NIC "Tender Status") go into a *human-in-the-loop queue*, or come from a paid feed (Apify).
- Web first, then mobile (Expo/React Native) using the **same API and shared TypeScript types**. Also make the web app an installable PWA.

---

## 2. Research summary — existing open-source / paid options

No complete open-source product exists. Reuse these:

| Resource | Type | How we use it |
|---|---|---|
| https://github.com/CivicDataLab/assam-tenders-data | Open source (Scrapy, NIC portal scraper) | Reference for the GePNIC spider (look at `code/scraper`) |
| https://github.com/CivicDataLab/himachal-pradesh-health-procurement-OCDS | Open source (Scrapy + OCDS conversion) | Reference for data model / OCDS export |
| https://github.com/switchr24/mcp-india-tenders | Open source MCP server, OCDS-format Indian tenders | Reference only |
| https://github.com/open-contracting/ocds-index / OCDS standard (https://standard.open-contracting.org) | Open standard | Our `tender`/`award` fields map to OCDS so we can export it |
| https://kingfisher-collect.readthedocs.io | Open source Scrapy framework for procurement data | Spider patterns, retry and politeness settings |
| Apify `automatic/gem-bid-results` | Paid (~$4 / 1,000 results) | GeM L1/L2/L3 + seller prices fallback feed |
| Apify `ironlabs/gepnic-tenders` | Paid | CPPP + ~27 state NIC portals fallback feed |
| Apify `jungle_synthesizer/india-eprocure-tender-scraper` | Paid | CPPP organisation-wise listing (no CAPTCHA) |
| Apify `foxlabs/india-government-tenders` | Paid | GeM + CPPP + states combined feed |
| Tender247, BidAssist, TenderTiger, TendersAgent | Commercial SaaS | UX benchmarks only |

---

## 3. Data sources and what is possible

| Source | URL | New tenders + docs | Corrigendum | Results (L1/L2/L3, names, prices) | Method |
|---|---|---|---|---|---|
| GeM | https://bidplus.gem.gov.in | Yes (public list + bid PDF) | Yes | **Yes, public result pages** (`/bidding/bid/getBidResultView/{id}`) | Playwright; **needs Indian IP** |
| CPPP | https://eprocure.gov.in/cppp | Yes, via org-wise listing (no CAPTCHA) | Yes | AOC behind CAPTCHA → human queue / Apify | Scrapy |
| State NIC GePNIC portals (one template) | e.g. https://etender.up.nic.in, https://jharkhandtenders.gov.in, https://mptenders.gov.in, https://mahatenders.gov.in, https://eproc.rajasthan.gov.in, https://wbtenders.gov.in, https://hptenders.gov.in, https://eproc.punjab.gov.in, https://etenders.hry.nic.in, https://tntenders.gov.in, https://kppp.karnataka.gov.in (non-NIC), https://etenders.kerala.gov.in, https://eproc.bihar.gov.in (check), https://govtprocurement.delhi.gov.in, https://pmgsytenders.gov.in, https://defproc.gov.in | Yes ("Tenders by Organisation" / "Latest Tenders") | Yes | "Tender Status"/AOC usually CAPTCHA → human queue | One Scrapy spider class + per-portal config. **Verify each URL at build time and store the list in `portals.yaml`.** |
| State energy agencies | https://upneda.org.in, https://jreda.com/Tender_c, other SNAs (HAREDA, MEDA, GEDA, KREDL, TEDA, etc.), SECI https://www.seci.co.in | Yes (HTML/PDF lists) | Partial | Rare | Generic "HTML list" spider with CSS selectors in config |
| Other portals | Tenderwizard, nProcure (Gujarat), Telangana, AP eProcurement, IREPS (railways, login), PSU SAP Ariba (NTPC, BHEL, NHPC) | Mostly | Yes | Varies | Later phases, one adapter each |
| Private tenders | Company tender pages, newspaper tender sections, RSS | Partial | — | No | Generic HTML spider + manual entry form |

**Verifiability rule:** every record stores `source_url`, `source_portal`, `fetched_at`, `content_hash` and a raw snapshot (HTML/PDF) in object storage. The UI always shows an "Open on official portal" button and a "Last verified" time.

**Politeness rule:** ≤1 request/second per portal, max concurrency 2, proper User-Agent `TenderPulseBot/1.0 (internal)`, respect robots.txt, back off on errors, cache unchanged pages by hash.

---

## 4. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Monorepo | **pnpm workspaces + Turborepo** | Web, mobile and shared types in one repo |
| Web frontend | **Next.js 15 (App Router) + TypeScript + Tailwind CSS v4 + shadcn/ui + Radix + lucide-react** | Fast, accessible, beautiful components |
| Data fetching | TanStack Query + **TanStack Table** (virtualised tables) | Big tender lists |
| Charts | **Recharts** (or Tremor) | Analytics |
| Forms | react-hook-form + zod | Settings and filter forms |
| State (URL) | `nuqs` (filters stored in URL query) | Shareable filtered views |
| Mobile (Phase 7) | **Expo (React Native) + Expo Router + NativeWind** | Reuses API + types; push notifications |
| API | **Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2** | Same language as scrapers |
| Auth | FastAPI JWT (access + refresh), argon2 passwords; roles: admin, manager, analyst, viewer | Internal users |
| DB | **PostgreSQL 16** + `pg_trgm` + full-text search (`tsvector`) | Search + analytics |
| Queue/scheduler | **Celery + Redis + Celery Beat** | Crawls, alerts, extraction |
| Scrapers | **Scrapy** (HTML) + **Playwright** (GeM/JS) | Standard tools |
| PDF | `pdfplumber`, `pypdf`, Tesseract OCR (scanned) | Text extraction |
| AI extraction | **Claude API** (`claude-sonnet-5-5`; `claude-haiku-5-5` for cheap classification) | EMD, eligibility, BOQ, relevance scoring |
| Files | MinIO (S3-compatible) locally, S3/any S3 in production | Snapshots + documents |
| Email | SMTP (Gmail/Workspace or Amazon SES) + **React Email** or Jinja2 HTML templates | Alerts |
| Excel | `openpyxl` (styled sheets) | Exports |
| Types sharing | OpenAPI → `openapi-typescript` generates `packages/api-client` | Web + mobile use same types |
| Dev env | **Docker Compose** (postgres, redis, minio, mailpit) | One-command start on Windows |
| Tests | pytest (API, spiders with saved HTML fixtures), Vitest + Playwright (web e2e) | Quality |
| Hosting (later) | Indian VPS/cloud region (Mumbai) — required for GeM | Indian IP |

---

## 5. Repository structure

```
tenderpulse/
├─ CLAUDE.md                     # this file (or pointer to docs/MASTER_PLAN.md)
├─ docker-compose.yml            # postgres, redis, minio, mailpit
├─ .env.example
├─ turbo.json / pnpm-workspace.yaml / package.json
├─ apps/
│  ├─ web/                       # Next.js dashboard (PWA)
│  │  ├─ app/(auth)/login
│  │  ├─ app/(app)/dashboard
│  │  ├─ app/(app)/tenders/[id]
│  │  ├─ app/(app)/alerts
│  │  ├─ app/(app)/tracker
│  │  ├─ app/(app)/results
│  │  ├─ app/(app)/competitors/[id]
│  │  ├─ app/(app)/analytics
│  │  ├─ app/(app)/results-queue
│  │  ├─ app/(app)/sources
│  │  ├─ app/(app)/settings/...
│  │  ├─ components/ (ui/, tenders/, charts/, layout/)
│  │  └─ lib/
│  ├─ mobile/                    # Expo app (Phase 7)
│  └─ api/                       # FastAPI
│     ├─ app/main.py
│     ├─ app/core/ (config, security, db)
│     ├─ app/models/ (SQLAlchemy)
│     ├─ app/schemas/ (Pydantic)
│     ├─ app/routers/
│     ├─ app/services/ (alerts, extraction, export, dedupe, analytics, normalise)
│     ├─ app/workers/ (celery app, tasks, beat schedule)
│     ├─ alembic/
│     ├─ seed/ (demo data generator)
│     └─ tests/
├─ scrapers/
│  ├─ tenderpulse_scrapers/spiders/ (gem.py, gem_results.py, gepnic.py, cppp.py, html_list.py)
│  ├─ portals.yaml               # every portal: name, family, base_url, state, enabled, schedule
│  ├─ pipelines.py               # normalise → dedupe → upsert via API/DB
│  └─ tests/fixtures/            # saved HTML pages
└─ packages/
   ├─ api-client/                # generated TS types + fetch client
   ├─ ui-tokens/                 # design tokens shared by web + mobile
   └─ config/                    # eslint, tsconfig
```

---

## 6. Data model (PostgreSQL)

All tables have `id (uuid)`, `org_id`, `created_at` and `updated_at`.

- **source_portal**: `name`, `family` (gem|gepnic|cppp|html_list|tenderwizard|manual|apify), `base_url`, `state`, `enabled`, `schedule_cron`, `last_run_at`, `last_status`, `last_count`, `health` (ok|warning|down).
- **organisation** (buyer): `name`, `normalised_name`, `ministry`, `department`, `state`, `type` (central|state|psu|agency|private).
- **tender**: `portal_id`, `buyer_id`, `ref_no`, `portal_tender_id`, `title`, `description`, `category` (goods|works|services), `product_tags[]`, `tender_value`, `emd_amount`, `emd_exempt_msme` (bool), `doc_fee`, `published_at`, `bid_start_at`, `bid_end_at`, `bid_open_at`, `prebid_at`, `location`, `state`, `district`, `status` (open|closed|cancelled|awarded|retendered), `source_url`, `content_hash`, `snapshot_key`, `relevance_score` (0–100), `search_vector` (tsvector), `fetched_at`, `last_verified_at`. Unique key: (`portal_id`, `portal_tender_id`). A dedupe link table, **tender_duplicate**, links the same tender seen on multiple portals.
- **tender_document**: `tender_id`, `name`, `kind` (nit|boq|corrigendum|bid_doc|other), `url`, `storage_key`, `pages`, `text_extracted` (bool).
- **corrigendum**: `tender_id`, `published_at`, `title`, `changes` (jsonb: field, old, new), `document_id`.
- **extracted_fields**: `tender_id`, `emd`, `tender_value`, `turnover_req`, `experience_req`, `oem_required`, `msme_exemption`, `make_in_india_clause`, `bid_validity_days`, `performance_security_pct`, `boq_items` (jsonb), `key_dates` (jsonb), `eligibility_summary` (text), `confidence` (0–1), `model`, `verified_by_user_id`, `verified_at`.
- **bidder** (competitor): `name`, `normalised_name`, `aliases[]`, `gstin`, `state`, `is_us` (bool, marks Enertech itself), `notes`.
- **bid_result**: `tender_id`, `bidder_id`, `rank` (1 = L1), `quoted_price`, `technical_status` (qualified|disqualified|unknown), `is_winner`, `awarded_value`, `award_date`, `source` (scraped|manual|apify|queue), `source_url`.
- **keyword_profile** (alert rule): `user_id`, `name`, `include_keywords[]`, `exclude_keywords[]`, `match_mode` (any|all|phrase), `states[]`, `portals[]`, `buyers[]`, `categories[]`, `min_value`, `max_value`, `max_emd`, `min_days_to_deadline`, `frequency` (instant|hourly|daily_digest|weekly), `channels[]` (email|in_app|push|whatsapp — whatsapp optional/non-blocking), `recipients[]`, `send_times[]` (default `09:00`,`17:00` IST), `attach_documents` (bool), `result_alerts` (bool), `active`.
- **alert_log**: `profile_id`, `tender_id`, `channel`, `sent_at`, `status`, `opened_at`.
- **bid_tracking**: `tender_id`, `stage` (identified|reviewing|go|no_go|preparing|submitted|tech_eval|fin_eval|won|lost|cancelled), `owner_user_id`, `our_quote`, `decision_reason`, `notes`, `checklist` (jsonb), `reminders` (jsonb).
- **results_queue_item**: `tender_id`, `url`, `reason` (captcha|login), `status` (pending|captured|skipped), `assigned_to`, `captured_html_key`.
- **saved_view**: `user_id`, `name`, `page`, `filters` (jsonb), `columns` (jsonb), `is_default`.
- **user**: `name`, `email`, `password_hash`, `role`, `phone`, `timezone` (default Asia/Kolkata), `notification_prefs` (jsonb), `theme`.
- **audit_log**, **crawl_run** (portal_id, started, finished, items_new, items_updated, errors, log).

Indexes: GIN on `search_vector` and the trigram on `title`; btree on `bid_end_at`, `state`, `status`, `portal_id`; `bid_result(bidder_id, tender_id)`.

---

## 7. Core services and logic

1. **Ingestion pipeline:** spider item → normalise (dates to IST, amounts to INR numeric, "Rs. 1.5 Lakh"/"₹ 2,00,000"/"1.2 Cr" parser) → hash → upsert → if changed, write a corrigendum diff → queue document download → queue extraction → queue alert matching.
2. **Dedupe:** same `ref_no` + buyer, or trigram title similarity > 0.85 + same deadline date → mark as duplicate, keep the richest record as primary.
3. **Relevance scoring:** a keyword + synonym dictionary for Enertech (UPS, online UPS, inverter, battery, SMF/VRLA, lithium, LiFePO4, BESS, energy storage, solar, PV, rooftop, off-grid, hybrid inverter, PCU, charge controller, power backup, stabiliser, servo, isolation transformer, battery bank, EV charger) + optional Claude Haiku yes/no score for the top candidates. Stored as `relevance_score`.
4. **Document extraction (Claude):** extract text → send it to Claude with a strict JSON schema → validate with Pydantic → store with a confidence score. Show "AI-extracted, verify" badges until a user verifies it. Never invent values; use `null` if not found and include the page reference for each field.
5. **Alert engine:** on each new/updated tender, match all active profiles (Postgres full-text + filters). Instant sends now; digests are batched by Celery Beat (daily 8:00 IST, weekly Monday 8:00 IST). Deadline reminders go out at 7 days, 3 days and 1 day for tracked tenders. Corrigendum alerts go to the owners of tracked tenders. Never send the same tender twice for the same profile.
6. **Bidder normalisation:** strip "M/s", "Pvt", "Private", "Ltd", "Limited", punctuation and case, then do a trigram match → suggest merges in the UI; admins confirm.
7. **Analytics:** materialised views refreshed nightly: competitor win rate, average discount (L1 vs estimated value), L1–L2 gap, wins by buyer/state/category, monthly tender volume and value, price per unit for normalised BOQ items.
8. **Excel export:** any table view → styled `.xlsx` (frozen header, filters, INR number format, hyperlinked source URL, a second sheet with the applied filters and export time).
9. **Results queue:** for CAPTCHA pages, users click "Open portal" (new tab), solve the CAPTCHA themselves, then save the page (Ctrl+S) and upload it, or paste the HTML. The parser extracts bidders, ranks and prices, the user reviews them, and then saves.
10. **Source health:** each crawl writes a `crawl_run`. If 0 items in 2 consecutive runs, or if the error rate is over 30%, the portal shows as `warning`/`down` and an admin email is sent.
11. **Channel isolation (WhatsApp is optional & non-blocking):** every channel is sent independently (email, in-app, push, WhatsApp). A channel that is not configured is skipped silently; a failure is logged in `alert_log` (status `failed`) and **never** blocks, delays or rolls back the other channels, the crawl, the alert matching or any user action. WhatsApp sends go through their own Celery queue with a short timeout and no retries that hold up other tasks.
12. **Alert send times:** each profile has `send_times[]` (default 09:00 and 17:00 IST); digests go out at those times. Alert e-mails link (or attach, if small) the tender document and any corrigendum/addendum.
13. **Result alerts:** when a result is saved (scraped, queue or manual) for a tracked tender, a keyword-profile match, or a watched competitor, notify the subscribers by e-mail + in-app.
14. **AI assistant ("Ask TenderPulse"):** natural-language questions in English, Hindi or Hinglish → Claude with tool calls on our DB (search tenders, results, competitors) → answer with linked records. Read-only tools; never invents data.

---

## 8. API (FastAPI) — main endpoints

```
POST /auth/login, /auth/refresh, /auth/logout ; GET /auth/me
GET  /tenders?q=&state=&portal=&buyer=&category=&status=&min_value=&max_value=&max_emd=&deadline_from=&deadline_to=&relevance_min=&tracked=&sort=&page=&page_size=
GET  /tenders/{id} (incl. documents, corrigenda, extracted_fields, results, duplicates, tracking)
POST /tenders/{id}/track ; PATCH /tracking/{id} ; GET /tracking?stage=
POST /tenders/{id}/extract (re-run AI) ; PATCH /tenders/{id}/extracted (verify/edit)
GET  /tenders/export.xlsx?<same filters>
GET/POST/PATCH/DELETE /alerts/profiles ; POST /alerts/profiles/{id}/test ; GET /alerts/log
GET  /results?bidder=&buyer=&state=&from=&to= ; POST /results (manual) ; GET /results/export.xlsx
GET  /competitors ; GET /competitors/{id} ; POST /competitors/merge
GET  /analytics/overview ; /analytics/competitors ; /analytics/prices?item= ; /analytics/buyers
GET  /results-queue ; POST /results-queue/{id}/capture (upload HTML) ; POST /results-queue/{id}/skip
GET  /sources ; PATCH /sources/{id} ; POST /sources/{id}/run ; GET /sources/{id}/runs
GET/POST/PATCH /users (admin) ; GET/PATCH /settings/* ; GET/POST /saved-views
GET  /health
# Addendum (§18)
GET  /tenders?tab=fresh|live|archive|favourite&gem=&tender_type=&startup_exempt=&surety_bond=   ; POST/DELETE /tenders/{id}/favourite
POST /tenders/{id}/share (e-mail a colleague) ; POST /tenders/{id}/assign
GET  /competitors/compare?ids=a,b,c ; GET /results?bidder=&buyer=&category=&state=&outcome=won|lost|disqualified
GET  /reports/mis.xlsx ; GET /reports/mis.pdf ; GET /tenders/{id}/export.pdf
POST /assistant/ask   (Phase 0: demo answers; Phase 3: Claude tool calls)
```
Return paginated `{items, total, page, page_size}`. Every error is `{detail, code}`.

---

## 9. UI/UX design system (target: 10/10)

**Principles:** clarity over decoration; the most important info (deadline, value, EMD, relevance) is visible without clicking; keyboard-first for power users; every number is formatted for India; every record links to its official source; fast (lists under 200 ms with virtualisation); fully responsive; light + dark mode; WCAG 2.1 AA.

**Brand & tokens** (in `packages/ui-tokens`, used by Tailwind and NativeWind):
- Primary: Deep Teal `#0F766E` (hover `#115E59`) — "energy/trust". Accent: Amber `#F59E0B` (urgency, highlights).
- Neutrals: Slate scale (`#0F172A` … `#F8FAFC`). Backgrounds: light `#F8FAFC`, cards `#FFFFFF`; dark `#0B1220`, cards `#111827`.
- Status: success `#16A34A`, warning `#D97706`, danger `#DC2626`, info `#2563EB`.
- Deadline chips: >7 days slate, 3–7 days amber, <3 days red, closed grey (strikethrough).
- Rank colours: L1 gold `#CA8A04`, L2 silver `#64748B`, L3 bronze `#B45309`.
- Typography: **Inter** (UI; numbers with tabular figures), **JetBrains Mono** (ref numbers and IDs only). Sizes 12/13/14/16/20/24/30. Default body 14px.
- Radius 10px cards, 8px inputs; shadows subtle (`shadow-sm`); 4px spacing grid; content max width 1440px.
- Formatting: INR as `₹12,45,000` and short `₹12.45 L` / `₹3.2 Cr`; dates `09 Dec 2026, 3:00 PM IST`; relative times "in 2 days".
- Icons: lucide-react. Motion: 150–200 ms ease-out; respect `prefers-reduced-motion`.

**App shell:**
- Left sidebar (collapsible, icons + labels): Dashboard, Tenders, My Alerts, Bid Tracker, Results, Competitors, Analytics, Results Queue (badge count), Sources, Settings.
- Top bar: global search (**Ctrl+K command palette**: search tenders/competitors/buyers, jump to pages, run actions), a "New alert" button, a notifications bell (in-app feed), a theme toggle and the user menu.
- Mobile web: the sidebar becomes a bottom tab bar (Dashboard, Tenders, Tracker, Alerts, More).
- Empty states with an illustration + a clear action; skeleton loaders; toast notifications (sonner); confirm dialogs for destructive actions; an error boundary with "Retry".

**Keyboard shortcuts:** `Ctrl+K` palette, `/` focus search, `j/k` move in lists, `Enter` open, `t` track tender, `e` export, `f` open filters, `?` shortcuts help.

---

## 10. Screens (all views)

1. **Login** — email + password, "remember me", forgot password (email reset link), brand panel on the left.
2. **Dashboard**
   - KPI cards: New relevant tenders today, Closing in 7 days (tracked), Total open value matching my profiles, Win rate (last 12 months), Results pending in the queue.
   - "Closing soon" list (tracked tenders with countdown chips).
   - "New for you" feed (top relevance, with match keywords highlighted).
   - Charts: tenders per week by portal (stacked bar), value by state (India choropleth map or bar), our win/loss trend (line).
   - Source health strip (green/amber/red dot per portal family).
3. **Tenders (Explorer)** — the main screen.
   - Left filter panel (collapsible, counts beside options): keyword (with include/exclude chips), relevance slider, portal, state → district, buyer/organisation (async search), category, value range (₹ slider + inputs), EMD range + "MSME exempt" toggle, deadline range (quick: today/7d/30d), published date, status, "tracked only", "has corrigendum", "has results".
   - Top: result count, active filter chips (removable), sort (deadline asc, newest, value, relevance), view toggle **Table / Cards / Calendar**, column chooser, "Save view", "Export Excel", "Create alert from these filters".
   - Table columns: ★ track, relevance badge, title (bold) + buyer (muted), portal logo chip, state, value, EMD, deadline chip, status, corrigendum icon, docs count. Row hover shows quick actions (track, open source, copy ref).
   - A right-side **preview drawer** on row click (summary without leaving the list); `Enter` opens the full page.
   - Calendar view: deadlines by day.
4. **Tender detail**
   - Header: title, ref no (copy), buyer, portal chip, status, a big deadline countdown, value, EMD, buttons: Track / Change stage, Open on official portal, Download all docs (zip), Export.
   - Tabs: **Overview** (key facts grid, description, location, key dates timeline), **Eligibility** (AI-extracted fields with page references, confidence and a "Verify" button; editable), **Documents** (list + inline PDF viewer), **Corrigenda** (timeline with old → new diffs highlighted), **BOQ** (items table), **Results** (L1/L2/L3 table with rank medals, price, % above L1, winner badge; "Add result manually"; "Send to results queue"), **Similar & history** (past tenders from the same buyer/item with winners and prices), **Activity** (notes, comments with @mentions, audit trail).
   - "Duplicates on other portals" note when relevant.
5. **My Alerts (keyword profiles)**
   - List of profiles (cards): name, keywords, filters summary, frequency, channels, a "matches in last 7 days" count, an active toggle.
   - Create/edit (sheet or page): include keywords (chips + suggestions from the Enertech dictionary), exclude keywords, match mode, all the filters from the Explorer, frequency, channels, recipients (users or emails), a **live preview** ("23 tenders would match this week") and a "Send test email" button.
   - Alert log tab: sent alerts with status.
6. **Bid Tracker** — **Kanban** (Identified → Reviewing → Go/No-Go → Preparing → Submitted → Tech eval → Fin eval → Won/Lost) with drag-and-drop; also a list view. Cards show deadline chip, value, owner avatar and checklist progress. Card detail: owner, our quote, checklist (EMD paid, documents ready, OEM authorisation, etc.), reminders, notes, decision reason.
7. **Results (historical)** — a table of all bid results: tender, buyer, date, L1 bidder + price, our rank/price, number of bidders, awarded value; filters by bidder/buyer/state/date/item; export.
8. **Competitors**
   - List: name, tenders participated, wins, win rate, average discount vs estimate, states active, last seen; search + sort.
   - Competitor profile: KPIs, win/loss over time, **head-to-head vs Enertech** (both bid: who won, price gap), top buyers, states map, categories, price history per item, recent results, aliases, "Merge duplicates".
9. **Analytics** — tabs: Market (volume/value trends by portal/state/category), Pricing (item price history with min/median/max bands, L1–L2 gap distribution), Buyers (top buyers by value, our win rate per buyer), Our performance (funnel identified → bid → won, reasons for no-go/loss). All charts support filters + export to PNG/Excel.
10. **Results Queue** — a list of CAPTCHA/login-gated result pages with tender info. Actions: "Open portal" (new tab), "Upload saved page" / "Paste HTML" → parsed preview → confirm → saves `bid_result`. Assign to user; bulk skip.
11. **Sources** — a table of all portals (from `portals.yaml` + DB): family, state, enabled toggle, schedule, last run, items, health; "Run now"; run history with logs; an "Add source" form (generic HTML list: URL + CSS selectors with a test button).
12. **Settings**
    - **Profile:** name, phone, timezone, avatar, password change, 2FA (TOTP, later).
    - **Notifications:** per channel on/off, digest time, quiet hours, deadline reminder days (7/3/1 editable), corrigendum alerts on/off, in-app feed.
    - **Appearance:** theme (light/dark/system), density (comfortable/compact), default view (table/cards), default landing page, number format (Lakh/Crore vs Million).
    - **Company profile (used for eligibility matching):** company name, turnover per year, years in business, MSME/Udyam number status (yes/no — do not store the number unless needed), certifications (ISO, BIS, MNRE empanelment), OEM authorisations, product categories, past project values. Then the eligibility tab shows "You meet / don't meet" per criterion.
    - **Keywords dictionary:** manage product keywords, synonyms and negative keywords used for relevance scoring.
    - **Team & roles (admin):** invite users, roles, deactivate.
    - **Integrations (admin):** SMTP settings + "send test", Claude API key, Apify token, WhatsApp provider (optional, later — non-blocking), webhook. Secrets are stored encrypted and shown masked.
    - **Data & export:** default export columns, scheduled Excel report by email (weekly), data retention.
    - **Audit log (admin).**
13. **Notifications page / panel** — in-app feed with filters (alerts, corrigenda, deadlines, system), mark all read.
14. **Help** — a shortcuts list, a "How data is collected" page explaining sources and verification.

**Email templates:** instant alert (single tender card: title, buyer, value, EMD, deadline, matched keywords, buttons "View in TenderPulse" and "Official portal"); daily digest (grouped by profile, sorted by deadline, max 30 items with "see all" link); corrigendum alert (diff table); deadline reminder; weekly summary (new tenders, results, competitor wins). Mobile-responsive, light design with the brand teal header.

---

## 11. Mobile app plan (Phase 7)

- Expo + Expo Router + NativeWind, using `packages/api-client` and `packages/ui-tokens`.
- Screens: Login, Home (dashboard lite), Tenders list + filters (bottom sheet), Tender detail (tabs), Tracker (list by stage), Alerts (profiles toggle), Notifications, Settings.
- Push notifications via Expo Notifications (store device tokens in a `push_token` table; the alert engine adds a `push` channel).
- Offline: cache the last 200 tenders and the tracked list.
- The web app must also be a PWA (manifest, icons, offline shell) so phones can install it before the native app exists.

---

## 12. Security & compliance

- Do not solve CAPTCHAs automatically or bypass logins. Respect robots.txt and rate limits. Data is for internal use.
- Passwords are hashed with argon2; JWT access tokens last 15 min, refresh tokens 7 days (httpOnly cookie); role checks on every router.
- Secrets live only in `.env` (never committed); integration secrets in the DB are encrypted with a Fernet key.
- Input validation via Pydantic/zod; SQLAlchemy params only; CORS restricted.
- Audit log for logins, exports, settings changes and result edits.
- GeM needs an Indian IP: in production, host in an Indian region; in development, flag GeM spiders as `requires_india_ip` and skip them gracefully with a clear log message if blocked.

---

## 13. Environment (`.env.example`)

```
DATABASE_URL=postgresql+psycopg://tenderpulse:tenderpulse@localhost:5432/tenderpulse
REDIS_URL=redis://localhost:6379/0
S3_ENDPOINT=http://localhost:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
S3_BUCKET=tenderpulse
JWT_SECRET=change-me
FERNET_KEY=change-me
SMTP_HOST=localhost
SMTP_PORT=1025            # mailpit in dev, UI at http://localhost:8025
SMTP_USER=
SMTP_PASSWORD=
MAIL_FROM="TenderPulse <alerts@example.com>"
ANTHROPIC_API_KEY=
CLAUDE_MODEL=claude-sonnet-5-5
CLAUDE_FAST_MODEL=claude-haiku-5-5
APIFY_TOKEN=
APP_URL=http://localhost:3000
API_URL=http://localhost:8000
TZ=Asia/Kolkata
```

Dev start on Windows (PowerShell):
```
docker compose up -d
cd apps/api; python -m venv .venv; .venv\Scripts\activate; pip install -r requirements.txt; alembic upgrade head; python -m seed.demo; uvicorn app.main:app --reload --reload-dir app --port 8000 --timeout-keep-alive 75
pnpm install; pnpm --filter web dev
celery -A app.workers.celery_app worker -l info -P solo   # Windows needs -P solo
celery -A app.workers.celery_app beat -l info
```

---

## 14. Build phases (with acceptance criteria) — Claude updates the checkboxes

### Phase 0 — Foundation + full UI with demo data (do this FIRST)
Goal: the complete app looks and works end to end with **realistic seed data**, before any real scraping.
- [x] Monorepo, docker-compose (postgres, redis, minio, mailpit), `.env.example`, README with Windows commands.
- [x] FastAPI skeleton, all models + Alembic migration, auth with roles, `/health`.
- [x] Seed script: 300 realistic demo tenders (GeM, CPPP, UP, Jharkhand, MP, Maharashtra, UPNEDA, JREDA, SECI) for UPS/battery/solar/BESS and some irrelevant ones; corrigenda; documents (placeholder PDFs); 40 competitors with aliases; 150 bid results with L1–L5; 3 users (admin/manager/analyst); 4 alert profiles; 25 tracked tenders across stages. Clearly label the data as DEMO.
- [x] Design tokens + shadcn theme (light/dark), app shell, sidebar, top bar, command palette.
- [x] **All screens in section 10** built against the real API with demo data: Dashboard, Explorer (table/cards/calendar, filters, saved views, preview drawer), Tender detail (all tabs), Alerts (CRUD + live preview + test email to Mailpit), Tracker (kanban drag-drop), Results, Competitors (list + profile), Analytics, Results Queue (upload/paste flow with a sample HTML), Sources, Settings (all sections), Notifications, Login.
- [x] Excel export for tenders and results.
- [x] Responsive (mobile web bottom nav), dark mode, empty/loading/error states, keyboard shortcuts.
- [x] Tests: API pytest for tenders/filter/alerts/export; Playwright e2e: login → filter → open tender → track → create alert → export.
- [x] **Addendum (Dec 2026) in Phase 0:** new filters/fields (GeM vs non-GeM, tender type open/limited/single/global/PAC, MSME + Startup exemption, surety bond allowed) [A7]; list tabs Fresh / Live / Archive / Favourite [A8]; share a tender by e-mail + assign to a user [A11]; "Ask TenderPulse" AI chat **UI only** (canned demo answers / real filter parsing later) [A12]; compare 2–3 bidders side by side + "results where X participated" + won/lost/disqualified counts with region/buyer/time/value filters [A17]; search results by bidder, department, category, state [A18]; standard MIS Excel report (tracked tenders + status) + PDF export [A19].
- **Done when:** `docker compose up` + API + web run on Windows, all pages load with no console errors, Lighthouse accessibility ≥ 95, and the e2e test passes. ✅ Verified 2026-12-09: 44 pytest + Playwright e2e pass; Lighthouse accessibility 100 on all 13 pages (production build).

### Phase 1 — GeM
- [x] GeM bid list spider (Playwright), bid PDF download, detail parse, status updates.
- [x] GeM results spider → `bid_result` (all ranks, sellers, prices).
- [x] Apify import adapter (GeM results + tenders) as a fallback. *(GeM bids via any actor, modes off / fallback / only, max-items cap; needs the owner's token + actor to try live)*
- [x] Alert engine live (instant + daily digest) with real data; dedupe. *(engine unchanged from Phase 0; now fed by real GeM tenders — inbox delivery to be confirmed on the live server once Gmail is connected)*
- [ ] GeM PBP (Push Button Procurement) notices + forward/reverse auction (RA) tracking [A2]. *(RA tracking done: RA noted on the parent bid + corrigendum + alert, final RA prices replace the bid result; PBP notices (bestprice.gem.gov.in, short 3-day buys) not fetched yet; forward auctions are sales, not relevant)*
- [x] User-set alert send times (default 9 AM + 5 PM IST); document + corrigendum linked/attached in alert e-mails [A9]. *(per-alert send times, up to 4 a day; e-mails link the bid document and each corrigendum — linked, not attached)*
- [x] Tender RESULT alerts for tracked / keyword tenders and watched competitors [A10].
- [ ] WhatsApp channel (optional, non-blocking — §7.11) if a provider is configured.
- **Done when:** 10 closed GeM bids match the official result pages exactly; alerts are received in Mailpit/real inbox.
  - 2026-12-10: 10/10 closed GeM bids (7 two-packet, 3 single-packet) match the official result pages exactly (every bidder, rank and price).

### Phase 2 — CPPP + State NIC (GePNIC) + agencies
- [x] `portals.yaml` with all verified GePNIC portals; one configurable GePNIC spider. (UP, Jharkhand, MP, Maharashtra, Rajasthan — new NIC JSON service)
- [ ] CPPP org-wise spider; corrigendum detection with diffs. *(blocked: eprocure.gov.in/cppp is under emergency maintenance since 2026-12-10; API endpoints noted in §17)*
- [x] Generic HTML list spider configured for UPNEDA, JREDA, SECI and other SNAs.
- [x] Source health monitoring + admin email. (+ Pause all / Stop / 6-hour back-off / daily request cap)
- **Done when:** each enabled portal has a passing fixture test and a successful live run; counts roughly match the portal's listing.

### Phase 3 — Document intelligence
- [ ] PDF text + OCR; Claude extraction with JSON schema + page references; verify UI; company-profile eligibility match.
  - [x] Step 1 — PDF text + OCR: stored PDFs, text per page (`document_page`), Tesseract eng+hin for scanned pages, upload on the tender page, PDF/Text viewer.
  - [x] Step 2 — AI extraction (OpenAI, strict JSON schema) with page references, amount check against the cited page, verify UI, monthly budget + spend log (`ai_call`), auto-run for relevant open tenders.
  - [x] Step 3 — company-profile eligibility match (PQ table, Pass/Fail/Unsure).
- [x] Relevance scoring with dictionary + AI second opinion (OpenAI; Haiku in the original plan).
- [ ] Product classification on every tender: UNSPSC + GeM category + our own taxonomy [A6].
- [ ] "Ask TenderPulse" AI chat live: Claude tool calls on our DB, English/Hindi/Hinglish [A12].
- [x] PQ extractor: pre-qualification criteria table + match against company profile [A13].
- [ ] Annexure extractor → editable Word files auto-filled from company profile [A14].
- [ ] Bid document templates library (cover letter, undertakings, OEM authorisation, affidavits) [A15].
- [ ] BOQ-level awarded rates (item-wise L1) + BOQ search across tenders and results [A16].
- **Done when:** for 20 sample tenders, EMD/value/deadline extraction is ≥ 95% correct vs a manual check.

### Phase 4 — Results queue + competitor intelligence
- [ ] Parsers for CPPP/NIC result pages (uploaded HTML).
- [ ] Bidder normalisation + merge UI; analytics materialised views; competitor profile with real data.
- [ ] Historical backfill from 2018: GeM results archive + CPPP/NIC archives [A1].
- [ ] Bidder comparison / participation analytics on real data [A17].

### Phase 5 — Polish & ops
- [ ] Scheduled weekly Excel report, audit log, backups, error tracking (Sentry optional), production Docker images, deploy guide (Indian region).

### Phase 6 — More sources
- [ ] Tenderwizard, nProcure, Telangana, AP, other PSUs; private tender sources + manual entry form.
- [ ] Newspaper / e-paper tenders (scanned notice + OCR) and private company tenders [A3].
- [ ] Optional global / financier-funded tenders (World Bank, ADB, UNGM) [A4].
- [ ] Pre-tender intelligence: upcoming projects, annual procurement plans, DPR/budget approvals [A5].
- [ ] Read-only REST API + monthly OCDS-JSON dump [A20].

### Phase 7 — Mobile app
- [ ] Expo app per section 11 + push notifications; PWA polish.
- [ ] Mobile gets tender docs, corrigenda, push alerts and the AI chat [A21].

---

## 15. Rules for Claude while coding

1. Work one phase at a time; within a phase, make small commits with clear messages.
2. Before coding a spider, open the live portal page and save fixtures; never guess selectors.
3. Never auto-solve CAPTCHAs, never bypass logins, keep rate limits.
4. Never invent tender data in production code; demo/seed data must be clearly marked `is_demo = true` and be easy to wipe (`python -m seed.wipe_demo`).
5. Type everything (TypeScript strict, Pydantic, mypy-friendly Python). Regenerate `packages/api-client` after API changes.
6. Every screen must handle loading, empty, error and permission-denied states.
7. Use the design tokens; no random colours or font sizes.
8. After each phase: run the tests, run the app, check the browser console and update the checkboxes in section 14.
9. Keep this file updated when decisions change (add a "Decision log" entry at the bottom).

---

## 16. First prompt to send to Claude in VS Code

```
Read CLAUDE.md fully. It is the master plan for TenderPulse, our internal tender alert & analytics software.

Start with Phase 0 only (section 14): set up the monorepo, docker-compose, FastAPI with all models/migrations/auth, the demo seed data, and the complete Next.js UI for every screen in section 10 using the design system in section 9, working against the real API with the demo data. I am on Windows, so use PowerShell-friendly commands.

Work in this order and show me progress after each step:
1) Plan the files you will create, then scaffold the repo + docker-compose + .env.example + README.
2) API: models, Alembic migration, auth, all endpoints in section 8 (real logic, demo data), Excel export.
3) Seed script with realistic DEMO data (section 14, Phase 0).
4) Web: design tokens, app shell, command palette, then each screen in section 10 one by one.
5) Tests (pytest + Playwright e2e), then run everything and fix all errors.

Do not build real scrapers yet. When Phase 0 is done, tick the checkboxes in section 14, tell me exactly how to run it, and wait for my go-ahead before Phase 1.
```

---

## 18. Addendum — Tender247 / TenderTiger proposals (Dec 2026)

Referenced as **[A1]…[A21]** in the phase checklists. Alerts are e-mail + in-app (+ mobile push later); WhatsApp stays as an optional, non-blocking channel (§7.11).

**Data / sources**
1. Historical backfill from 2018: GeM results archive + CPPP/NIC archives (vendors sell "data since 2018"; otherwise we start empty). — Phase 4
2. GeM PBP (Push Button Procurement) notices + GeM forward/reverse auction (RA) tracking. — Phase 1
3. Newspaper/e-paper tenders (scanned notice image + OCR) and private company tenders. — Phase 6
4. Optional: global/financier-funded tenders (World Bank, ADB, UNGM) for the export business. — Phase 6
5. Pre-tender intelligence: upcoming projects, annual procurement plans, DPR/budget approvals. — Phase 6
6. Product classification: UNSPSC + GeM category + our own product taxonomy on every tender. — Phase 3

**New filters / fields**
7. GeM vs non-GeM, tender type (open / limited / single / global / PAC), MSME exemption, Startup exemption, surety bond allowed (in place of EMD/PBG). New `tender` fields: `tender_type`, `startup_exempt`, `surety_bond_allowed`. — Phase 0
8. List tabs: Fresh (published in last 24 h), Live (open), Archive (closed/awarded/cancelled), Favourite (starred by me; new `tender_favourite` table). — Phase 0

**Alerts**
9. Alert send times users can set (default twice a day: 9 AM and 5 PM IST); attach or link the tender document and corrigendum/addendum in the alert e-mail. — Phase 1
10. Tender RESULT alerts: e-mail when a result is published for tracked or keyword tenders, or for a watched competitor. — Phase 1
11. Share/forward a tender to a colleague by e-mail + assign it to a user. — Phase 0

**AI**
12. AI chat assistant ("Ask TenderPulse") in the web app: natural-language search in English, Hindi and Hinglish, e.g. "UPS tenders above ₹50 L in UP closing this week". Claude with tool calls on our DB. — UI in Phase 0, live in Phase 3
13. PQ extractor: pre-qualification criteria table + match against the company profile. — Phase 3
14. Annexure extractor: pull annexure/form formats from the tender PDF into editable Word files, auto-filled from the company profile. — Phase 3
15. Bid document templates library (cover letter, undertakings, OEM authorisation, affidavits). — Phase 3

**Results / competitors**
16. BOQ-level awarded rates (item-wise L1 price) + BOQ search across all tenders and results. — Phase 3
17. Compare any 2–3 bidders side by side; "results where competitor X participated"; won/lost/disqualified counts; filter by region, buyer, time and value. — Phase 0 (demo data), Phase 4 (real data)
18. Search results by bidder, department, category and state. — Phase 0

**Exports / integration**
19. Standard MIS Excel report (tracked tenders + status) + PDF export. — Phase 0
20. Read-only REST API / monthly OCDS-JSON dump of our data. — Phase 6

**Mobile**
21. Mobile app gets tender docs, corrigenda, push alerts and the AI chat. — Phase 7

---

## 17. Decision log
- 2026-12-09: Internal tool for Enertech first; CAPTCHA pages via a human queue + paid feeds; web first (PWA), then Expo mobile; stack as in section 4.
- 2026-12-09: Docker ports on this machine: Postgres **5434**, Redis **6380** (5432/5433/6379 already used locally). MinIO images are no longer public → S3-compatible **SeaweedFS** in docker-compose (same `S3_*` env vars).
- 2026-12-09: Added the Tender247/TenderTiger addendum (§18, [A1]–[A21]) to the phases. WhatsApp kept as an **optional, non-blocking** channel (§7.11) — it never blocks e-mail/in-app alerts or any other process.
- 2026-12-09: Web dev server on **3200** (e2e on **3210**) — ports 3000/3100 are used by another local project. `APP_URL`/`CORS_ORIGINS` updated to match.
- 2026-12-09: Demo competitors use fictional company names (no real company is shown with invented prices/wins); demo buyers are real public bodies and every demo row is `is_demo = true`.
- 2026-12-09: Phase 0 done. WhatsApp dispatch runs **last** inside its own DB savepoint, so a WhatsApp/DB failure can never roll back e-mail or in-app delivery. API tests use a separate `tenderpulse_test` DB; e2e runs against a production build on :3210. Run uvicorn with `--reload-dir app` so test runs do not restart the dev API.
- 2026-12-09: **Hosting = Hostinger VPS (India/Mumbai) + Coolify.** One Docker Compose app (`docker-compose.prod.yml`: web, api, worker, redis) and a Coolify-managed PostgreSQL (`DATABASE_URL` accepts Coolify's `postgres://` URL). Only `web` is public; the browser and the mobile app reach the API through `https://<domain>/api`, so web and app share one API and one database. Mobile clients send `X-Client: mobile` and get the refresh token in the body instead of a cookie.
- 2026-12-09: `.env` cut to the 8 settings that matter (`DATABASE_URL`, `JWT_SECRET`, `APP_URL`, `SMTP_*`, `MAIL_FROM`). Removed unused S3/SeaweedFS (documents are not stored yet), `API_URL`, `CORS_ORIGINS` (derived from `APP_URL`), `FERNET_KEY` (derived from `JWT_SECRET`), `TZ`, Claude/Apify keys (set in Settings → Integrations when needed). Secure cookies switch on automatically for an `https://` `APP_URL`; the API refuses to start in production with a weak `JWT_SECRET`.
- 2026-12-09: UI refinement: numbers use Inter with tabular figures (aligned, never wrapping); JetBrains Mono only for IDs/ref numbers (supersedes "amounts in tables" in §9). Results list shows L1 and L2 bidder + price. Phones get card lists instead of wide tables.
- 2026-12-09: **E-mail goes through the Gmail API with Google OAuth** (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, scope `gmail.send` only) instead of an SMTP password; these replace `SMTP_*` in `.env`. The refresh token is obtained once with `python -m seed.google_auth` (loopback OAuth, Desktop client). Without the Google keys, mail falls back to SMTP (Mailpit locally); an SMTP server saved in Settings → Integrations still overrides both. No new dependency (`httpx`).
- 2026-12-09: Coolify networking: `api` and `worker` join Coolify's external `coolify` network in `docker-compose.prod.yml` to reach the Coolify PostgreSQL. "Connect to Predefined Network" stays off, because it renames compose services and breaks `http://api:8000` / `redis://redis`.
- 2026-12-10: **Gmail is connected in the app** (Settings → Integrations → Connect Gmail): standard OAuth web flow with a signed 10-minute `state`, `gmail.send` + `openid email` scopes, refresh token and client secret stored encrypted in `app_settings`. `.env` is now 3 settings (`DATABASE_URL`, `JWT_SECRET`, `APP_URL`). Mail route order: SMTP saved in Settings → connected Gmail → optional `GOOGLE_*` env (headless, `seed.google_auth`) → env SMTP (Mailpit). The saved SMTP server now applies to every e-mail, not only the test.
- 2026-12-10: **Stage 0 (go live with real data):** the live database holds no demo rows (never seeded); `seed.wipe_demo` stays available. `source_portal` rows now load automatically from `scrapers/portals.yaml` (Sources page and every scheduled crawl), only families with a working fetcher (`gem`) start enabled.
- 2026-12-10: **AI provider for Phase 3 = OpenAI** (key in Settings → Integrations; provider kept switchable) instead of Claude, at the owner's request. **Apify** stays an optional, off-by-default fallback with a spend limit. The Hostinger VPS is in India (`ipinfo` = IN; GeM/CPPP/UP NIC reachable), so no proxy or second server is needed.
- 2026-12-10: **GeM fetcher (Phase 1):** GeM serves a JavaScript browser check, so the worker drives a plain headless Chromium (Playwright) — no stealth plugins, no CAPTCHA solving, no login; if GeM refuses the browser the run fails visibly and Apify is the fallback. It calls GeM's own public `all-bids-data` search (the page's CSRF token, ≤1 request/s) once per keyword from the keyword dictionary (hyphens → spaces, GeM rejects them; a keyword stops after 5 pages without a relevant bid because GeM's "contains" search ORs the words). Only bids that score > 0 against the dictionary are stored. Reverse auctions are skipped for now (tracked under [A2]). GeM's search JSON writes IST wall-clock times with a `Z` suffix — they are stored as IST.
- 2026-12-10: GeM details come from the bid PDF (`pypdf`, English half of each bilingual label): EMD (0 when "not required"), estimated value, turnover/experience, MSE/startup relaxation, surety bond, bid opening time, buyer organisation, and the delivery state (state-government buyer, else consignee PIN → state). Stored in `tender` + `extracted_fields` with `model = "gem-bid-document"`. Results come from the public result page (`getBidResultView`, or `getSinglePacketResultView` for single-packet bids); the winner is the lowest-ranked bidder not disqualified; GeM's "(MSE) / Social Category / Under PMA" labels are stripped from seller names. New column `tender.result_checked_at` (migration 0003). Deadline/value/EMD changes on the portal become corrigenda and notify the tracked tender's owner. Relevance now scales down multi-item GeM titles by the share of items that match.
- 2026-12-10: The API image and the worker image are separate Docker targets: only the worker (`target: worker`, `shm_size: 512mb`) ships Chromium. Crawls run in Celery (`crawl.scheduled` every 2 h at :10, `crawl.portal` for "Run now"; Redis visibility timeout 4 h). Default digests go out at 09:00 and 17:00 IST. Manual run: `python -m app.scrapers.run gem`.
- 2026-12-10: **Alert send times [A9]:** `keyword_profile.send_times` (default `09:00`,`17:00` IST, ≤4, rounded to 15-minute slots), `attach_documents` (links the bid document + each corrigendum in alert e-mails; links rather than attachments because GeM PDFs need the portal's browser check) and `result_alerts` (migration 0004). Beat checks digests every 15 minutes (`alerts.dispatch_due`); weekly digests go on Monday at the first send time. A tender is still never sent twice to one alert.
- 2026-12-10: **Result alerts [A10]:** when results are saved (scraped, results queue or manual) the tracked tender's owner, the owners of matching alerts with result alerts on, and — when a watched competitor (`bidder.watched`, "Watch" on the competitor page) took part — everyone in the organisation get one in-app notification + one e-mail listing the reasons. Nothing is re-sent when a re-check finds the same winner. Users' "Result alerts" / channel switches in Settings → Notifications are respected.
- 2026-12-10: **GeM reverse auctions [A2]:** RA rows in the GeM search are recorded on their parent bid (`tender.ra_number/ra_portal_id/ra_end_at`), added to its history as a corrigendum-style entry and notified to the tracker owner; after the RA ends its own result page (`getBidResultView/{ra id}`, "RA DETAILS") replaces the bid result. Direct RAs (no parent bid) are skipped. PBP notices live on a separate site (bestprice.gem.gov.in) and are not fetched yet. Fixed: replacing results deleted rows through a possibly stale relationship list; now deleted in SQL.
- 2026-12-10: **Apify fallback:** Settings → Integrations → Apify (token encrypted, actor, mode off / fallback / only, max items per run, optional JSON input template). Fallback runs only when our own GeM fetch fails the run; items are mapped tolerantly (raw GeM rows or flat items with a GeM bid number) and stored with the same relevance rules. The OpenAI key field replaces the Claude key field in the UI.
- 2026-12-10: The owner's mobile-app mockups are described in `docs/design/mobile-app-reference.md`; follow them for Phase 7 and UI/UX work.
- 2026-12-10: **State NIC portals (GePNIC):** the NIC portals moved to a JSON service (`/nggepnic_home_service`). We use only calls that need no CAPTCHA: organisation list → each organisation's active tenders (50 per page) → tender details for relevant ones. Titles that are only a reference number are judged on one detail call; tenders found not relevant are remembered until they close so they are not looked up again. Live state-portal rows start switched off; switch them on in Sources.
- 2026-12-10: **Crawl safety:** global Pause all / Resume (Manager), Stop per run (checked every 20 requests), automatic 6-hour back-off on HTTP 403/429 with an admin alert, a daily request cap per portal (default 3,000, Admin setting) and an admin alert when a portal turns "down". Still no CAPTCHA solving, no login bypass, no disguise; ≤1 request/second per portal.
- 2026-12-10: **Agency websites:** one `html_list` fetcher reads JREDA and SECI list tables by their header names, UPNEDA through the JSON page method its own page uses, and custom sources through their saved CSS selectors. One list request per run (twice a day, 09:10 and 17:10 IST), robots.txt respected, only open + relevant tenders stored; SECI rows whose GeM bid we already hold are not stored twice. `portals.yaml` now refreshes name/URL/state of registry rows (enabled flag and settings are kept).
- 2026-12-10: **CPPP deferred:** the portal is now a SPA (API `eprocure.gov.in/cppp/cpppapi`, `getCpppCentralTenderGried` / `getSpppStateTenderGried`) but redirects to an emergency-maintenance notice. Build the fetcher when it is back.
- 2026-12-10: **Document text (Phase 3 step 1):** tender PDFs are kept on disk (`DOCUMENTS_DIR`; in Docker the `documents` volume shared by api + worker — move to S3-compatible storage if disk gets tight) and read page by page into `document_page` (pdfium text; pages with < 40 letters/digits are OCR'd with Tesseract eng+hin at 200 dpi, ≤ 60 OCR pages per document, ≤ 300 pages, ≤ 25 MB). Sources: GeM bid PDFs (saved by the GeM crawl), direct PDF links on agency sites (beat job `documents.pending` every 20 min, ≤ 1 download/s, paused with Pause all), and user uploads (Analyst+). NIC portal documents need a CAPTCHA, so they show "On portal only" with a link and an upload prompt. Real documents without a stored file are no longer replaced by the demo placeholder PDF. Tesseract chosen over a paid OCR API (free, runs on our server, no document leaves it).
- 2026-12-10: **AI extraction (Phase 3 step 2):** OpenAI Chat Completions over plain HTTPS with a strict JSON schema (no SDK), default model `gpt-4.1-mini` (changeable in Settings → Integrations, with price overrides for unknown models). The prompt carries the read document text with `[P<n>]` page markers (NIT first; long tenders keep the first pages of each document plus pages mentioning eligibility, money, dates or quantities, ≤ 80k characters); every value cites its marker. Amounts (EMD, value, turnover, fee) must appear on the cited page (₹ / lakh / crore formats) or they are flagged "check", lower the confidence and are not copied onto the tender. Verified extractions are never overwritten; values from portal data (GeM bid document, NIC details) are kept and only gaps are filled. Every call is logged in `ai_call` with tokens and ₹ cost; the monthly budget (default ₹1,000; 0 = off) is checked before each call. Beat `ai.extract_pending` (:15/:45) reads relevant open tenders with read documents, at most 20 per run, no retry within 24 h. Migration 0006 (`extracted_fields.clauses`, `ai_call`). This replaces "Claude" in §5/§7.4 for go-live, as decided earlier.
- 2026-12-10: **Can we bid? (Phase 3 step 3, [A13]):** the AI extraction also returns the pre-qualification criteria (same call, no extra cost), each with a category (turnover, net worth, years in business, similar work, certification, registration, OEM, MSME, local content, other), amount / years / count / item and its page; amounts not found on the cited page are flagged. A rule engine (`app/services/eligibility.py`, no AI, free, recomputed on every view so profile edits apply at once) marks each criterion meet / fail / unsure with a reason and "your profile" value; overall = not eligible if any fail, eligible if all meet, else check. Tenders read from portal fields (GeM bid document) get criteria from turnover / experience / OEM / Make in India. Company profile gains net worth, completed orders (value, year) and registrations. Similar-work matches by value and period only; the user confirms similarity.
- 2026-12-10: **AI relevance check (Phase 3):** the keyword dictionary still decides what is stored; the AI then gives a second opinion on new keyword matches (open, real, last 30 days), 25 tenders per request with the company's products / dictionary / negative terms as context, every 15 minutes (≤ 100 per run, same monthly budget and `ai_call` log, switch in Settings). Columns `keyword_score`, `ai_relevant`, `ai_score`, `ai_reason`, `ai_checked_at` (migration 0007). `relevance_score` = keyword score until judged; then not relevant → min(keyword, 10), relevant → 0.4 × keyword + 0.6 × AI score; crawls keep the verdict when they re-score. Not-relevant tenders are left out of alert e-mails (`hide_not_relevant` in alert filters) and of AI document reading, never deleted. Users can mark a tender relevant / not relevant / clear on its page; the AI never overrides a user's verdict.

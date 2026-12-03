# DentalReach AI

**DentalReach AI is an open-source prospecting tool. It uses an autonomous agent to find dental clinics, study their public websites, spot where AI or web services could help them, and draft personalised outreach for you to review.**

The research is done by a **Claude Managed Agent**. Anthropic hosts the agent loop, and the agent uses web search and web fetch to do the work. Your local FastAPI backend creates a session for each research project, streams the agent's events live to a Next.js dashboard, validates everything the agent submits, scores each lead, and stores the results in PostgreSQL.

> Nothing is ever sent automatically. All outreach stays in **draft** until you review it, edit it, approve it, and copy it into your own email or LinkedIn.

Everything runs directly on your machine: Python, Node.js and PostgreSQL. **No Docker.**

---

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Prerequisites](#prerequisites)
- [Quick start](#quick-start)
- [Detailed setup](#detailed-setup)
  - [1. Get an Anthropic API key](#1-get-an-anthropic-api-key)
  - [2. Configure `.env`](#2-configure-env)
  - [3. Set up PostgreSQL](#3-set-up-postgresql)
  - [4. Backend: install and migrate](#4-backend-install-and-migrate)
  - [5. Create your admin login](#5-create-your-admin-login)
  - [6. Provision the Managed Agent](#6-provision-the-managed-agent)
  - [7. Start the backend](#7-start-the-backend)
  - [8. Start the frontend](#8-start-the-frontend)
- [Using the dashboard](#using-the-dashboard)
- [Lead scoring](#lead-scoring)
- [Running tests](#running-tests)
- [Publishing safely on GitHub](#publishing-safely-on-github)
- [Security and data handling](#security-and-data-handling)
- [Troubleshooting](#troubleshooting)
- [Project structure](#project-structure)
- [API reference](#api-reference)
- [Design decisions and trade-offs](#design-decisions-and-trade-offs)

---

## What it does

Enter a country, a city or region, and how many clinics you want. You can also pick a dental specialty and the services you want to focus on. Example:

> *Find 30 dental clinics in London, UK, and identify businesses that could benefit from AI voice receptionists, better appointment booking, or website improvements.*

The agent then:

1. **Discovers real clinics** from public search results. It prefers each clinic's own website.
2. **Checks for duplicates** against your database before spending effort on a clinic.
3. **Analyses each website:** booking options (phone-only? online? after hours?), how easy contact details are to find, signs of mobile usability, navigation, existing chat widgets, and obvious problems.
4. **Identifies opportunities** for four service lines: **AI Voice Receptionist**, **AI Website Chatbot**, **Appointment Automation**, and **Website & SEO**.
5. **Records evidence** for every finding: what was observed, why it matters, a supporting quote or description, the source URL, a confidence level, and whether it was *verified* or *inferred*.
6. **Proposes a lead score** for each category. The backend recomputes the final score with evidence-based rules.
7. **Drafts outreach:** an initial email, a follow-up after 3 days, a final follow-up after another 4 days, 2–3 subject lines, a LinkedIn connection note, and a recommended primary service with a rationale.

You watch it work in real time, then review the prospects, their evidence and scores, and edit and approve the drafts.

## How it works

```
 Browser (Next.js dashboard, localhost:3000)
   │  fetch + EventSource (httpOnly session cookie, CSRF header)
   ▼
 FastAPI backend (localhost:8000) ─────────────── PostgreSQL
   │  • REST API + Server-Sent Events                • projects, sessions, clinics,
   │  • one background "session runner" per project     findings, services, outreach,
   │  • validates agent output, dedupes, scores         event log, users
   │
   │  Anthropic Python SDK (API key stays here)
   ▼
 Claude Managed Agents (Anthropic cloud)
   • Agent: "Dental Clinic Prospecting & Research Agent"
     (system prompt: agents/dental_research_agent.md)
   • Tools: web_search, web_fetch + 4 custom tools answered by the backend:
       check_existing_clinic · report_progress · save_clinic_research · finish_research
   • Environment: cloud sandbox with all sandbox tools (bash/files) disabled
   • One session per research run, with a hard USD budget
```

**Flow of a research run**

1. `POST /research/projects/{id}/start` creates a Managed Agents **session** (`client.beta.sessions.create`) with a spend **budget**, and stores the session ID in PostgreSQL.
2. The runner opens the session's **event stream first**, then sends the research brief as a `user.message`.
3. As the agent works, every event (searches, page fetches, messages, errors) is redacted and summarised, then written to the `research_events` table. The dashboard receives it over **SSE**.
4. When the agent calls a **custom tool** such as `save_clinic_research`, the backend validates the payload with Pydantic. Valid data is saved (with dedupe and server-side scoring) and the result goes back to the agent as `user.custom_tool_result`. If validation fails, the agent gets the exact errors (`is_error: true`) so it can fix the payload and retry.
5. The run ends when the session goes idle with a final stop reason (`end_turn`, `retries_exhausted`, `budget_reached`, `refusal`) or terminates.

**Stop, resume and recovery**

- **Stop** sends `user.interrupt`. The agent halts at a safe point, and the project becomes `stopped`.
- **Resume** re-attaches to the same session. It catches up on any events missed while disconnected (event history, deduplicated by event ID), answers any tool call left pending, and asks the agent to continue. For a budget-paused session, it raises the session budget instead.
- If the stream drops, the runner reconnects automatically with backoff. If the backend restarts, it re-attaches to running sessions on startup.
- **Delete agent session** permanently deletes the session and its history at Anthropic. Your saved clinics and drafts are kept.

## Prerequisites

| Requirement | Version | Check with |
|---|---|---|
| Python | **3.11 or newer** (3.12 recommended) | `python3 --version` |
| Node.js | 20 or newer (22 recommended) | `node --version` |
| pnpm | 9 or newer | `pnpm --version` (install: `npm install -g pnpm`) |
| PostgreSQL | 14 or newer, running locally or remotely | `psql --version`, `pg_isready` |
| Anthropic API key | with access to **Managed Agents** (beta) | see step 1 |
| Gitleaks *(optional, recommended)* | 8.x | `gitleaks version` |

> **Python version note:** Ubuntu 22.04 ships Python 3.10 as `python3`, which is too old. Install 3.11+ (for example `sudo apt install python3.12 python3.12-venv`, or use [pyenv](https://github.com/pyenv/pyenv)), then create the virtualenv with that interpreter (`python3.12 -m venv .venv`).

## Quick start

For people who already have PostgreSQL running and an API key. Each step is explained in [Detailed setup](#detailed-setup).

```bash
git clone <your-fork-url> dentalreach-ai && cd dentalreach-ai
cp .env.example .env                       # then edit .env (see step 2)

# Database (see step 3 for creating the role and database)
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
cd ..

python scripts/create_admin.py --email you@example.com   # venv still active; prompts for a password
python scripts/provision_managed_agent.py                # prints IDs; paste them into .env

./scripts/start-backend.sh                  # terminal 1 → http://localhost:8000/docs
./scripts/start-frontend.sh                 # terminal 2 → http://localhost:3000
```

## Detailed setup

### 1. Get an Anthropic API key

1. Sign in to the Claude Console at <https://platform.claude.com>.
2. Open **Settings → API keys** and create a key. Copy it now; you won't be able to see it again.
3. Make sure your organization has access to **Managed Agents**. It's a beta feature. If session creation returns `403` or `404`, see [Troubleshooting](#troubleshooting).
4. Optional: on **Settings → Capabilities**, make sure **web search** and **web fetch** are not disabled for your organization. The agent needs both.

The key goes only into `.env`, which is git-ignored. It is read by the backend and never sent to the browser.

**Costs:** each session is billed for model tokens, web searches, and session runtime. Every session gets a hard spend cap from `SESSION_BUDGET_USD` (default $10). The agent pauses when it reaches the cap, and you can resume to continue.

### 2. Configure `.env`

```bash
cp .env.example .env      # only if you don't already have a .env
chmod 600 .env
```

Then edit `.env`. The important values:

| Variable | What to put there |
|---|---|
| `ANTHROPIC_API_KEY` | Your key from step 1 |
| `ANTHROPIC_MODEL` | Model for the agent. Default `claude-opus-5-5` |
| `ANTHROPIC_EFFORT` | `low` / `medium` / `high` / `xhigh` / `max` (default `high`) |
| `ANTHROPIC_AGENT_ID`, `ANTHROPIC_ENVIRONMENT_ID` | Leave blank for now. Step 6 prints them |
| `ANTHROPIC_AGENT_VERSION` | Optional. Pins sessions to one agent version |
| `ANTHROPIC_WORKSPACE_ID` | `default`, or your Console workspace ID (used only for "Open in Claude Console" links) |
| `SESSION_BUDGET_USD` | Hard spend cap per session (USD) |
| `DATABASE_URL` | `postgresql+asyncpg://USER:PASSWORD@HOST:5432/DBNAME` |
| `TEST_DATABASE_URL` | A **separate** database for tests (its tables are dropped and recreated) |
| `JWT_SECRET` | A long random string. Generate one with `python3 -c "import secrets; print(secrets.token_urlsafe(64))"` |
| `FRONTEND_URL` | `http://localhost:3000` (the only origin allowed by CORS) |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` (public; the only value the browser sees) |
| `OUTREACH_SENDER_NAME`, `OUTREACH_COMPANY_NAME`, `OUTREACH_SERVICES_SUMMARY` | Used to sign and personalise drafts. If blank, drafts use `[Your Name]` / `[Your Company]` placeholders |
| `QUALIFIED_SCORE_THRESHOLD` | Score at or above which a lead counts as "qualified" (default 60) |

> Use `localhost` (not `127.0.0.1`) in **both** `FRONTEND_URL` and `NEXT_PUBLIC_API_URL`. The login cookie is `SameSite=Strict`, so the browser must see both servers on the same hostname.

### 3. Set up PostgreSQL

If PostgreSQL isn't installed yet:

```bash
# Ubuntu / Debian
sudo apt install -y postgresql
sudo systemctl enable --now postgresql

# macOS (Homebrew)
brew install postgresql@16
brew services start postgresql@16
```

Create a database user and two databases, one for the app and one for tests. Pick your own password:

```bash
# Ubuntu / Debian (runs as the postgres superuser)
sudo -u postgres psql -c "CREATE ROLE dentalreach LOGIN PASSWORD 'YOUR_PASSWORD';"
sudo -u postgres createdb -O dentalreach dentalreach
sudo -u postgres createdb -O dentalreach dentalreach_test

# macOS (Homebrew: your user is the superuser)
psql postgres -c "CREATE ROLE dentalreach LOGIN PASSWORD 'YOUR_PASSWORD';"
createdb -O dentalreach dentalreach
createdb -O dentalreach dentalreach_test
```

Then set these in `.env`:

```
DATABASE_URL=postgresql+asyncpg://dentalreach:YOUR_PASSWORD@localhost:5432/dentalreach
TEST_DATABASE_URL=postgresql+asyncpg://dentalreach:YOUR_PASSWORD@localhost:5432/dentalreach_test
```

Check the connection: `psql "postgresql://dentalreach:YOUR_PASSWORD@localhost:5432/dentalreach" -c "select 1"`.

An existing remote PostgreSQL server works the same way; just point `DATABASE_URL` at it.

### 4. Backend: install and migrate

```bash
cd backend
python3.12 -m venv .venv            # any Python 3.11+
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt     # or requirements-dev.txt to also get pytest + ruff
alembic upgrade head                # creates all tables
```

Other migration commands:

```bash
alembic current                     # show the applied revision
alembic downgrade base              # drop everything (careful!)
alembic check                       # verify the models and migrations are in sync
alembic revision --autogenerate -m "describe change"   # after changing models
```

### 5. Create your admin login

From the repository root, with the backend virtualenv active:

```bash
python scripts/create_admin.py --email you@example.com
```

You'll be asked for a password (at least 12 characters). It's stored as a bcrypt hash. Run the same command again to reset the password.

### 6. Provision the Managed Agent

This creates the **environment** and the **agent** in your Anthropic account. Run it **once**:

```bash
python scripts/provision_managed_agent.py --dry-run    # optional: preview the exact configuration
python scripts/provision_managed_agent.py
```

It prints something like:

```
Environment created: env_...
Agent created: agent_... (version 1)

ANTHROPIC_ENVIRONMENT_ID=env_...
ANTHROPIC_AGENT_ID=agent_...
```

Paste those two lines into `.env`. The script never edits `.env` itself.

After you change `agents/dental_research_agent.md`, the model, or the tool schemas, push the update to the **same** agent. This creates a new agent version; running sessions keep their version:

```bash
python scripts/provision_managed_agent.py --update
```

### 7. Start the backend

```bash
./scripts/start-backend.sh
```

This applies any pending migrations, then runs:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

(You can run that yourself from `backend/` with the venv active.)

- API: <http://localhost:8000>
- Interactive API docs: <http://localhost:8000/docs>
- Health check: <http://localhost:8000/health>

### 8. Start the frontend

In a second terminal:

```bash
./scripts/start-frontend.sh
# equivalent to: cd frontend && pnpm install && pnpm dev
```

Open <http://localhost:3000> and sign in with the admin account from step 5.

The frontend reads `NEXT_PUBLIC_API_URL` from the root `.env`. You can also set it in the shell, which takes precedence. For a production build: `cd frontend && pnpm build && pnpm start`.

## Using the dashboard

| Page | What you can do |
|---|---|
| **Dashboard** | Totals: projects, clinics, qualified prospects, average score, voice-receptionist and website opportunities, drafts awaiting review, and recent activity |
| **New research** | Enter country, city/region, number of clinics, optional specialty and services, then **Start research** |
| **Research project** (live view) | Agent status, current task, the real agent event timeline (searches, page reads, saves, errors), clinics found so far, **Stop**, **Resume**, **Start new run**, **Delete agent session**, and a link to the session trace in the Claude Console |
| **Prospects** | Searchable, sortable table with filters for city, minimum score, recommended service, and research status |
| **Prospect detail** | Business and public contact info, findings with evidence and source links, score breakdown with reasons and adjustments, recommended services, the AI opportunity analysis, and the editable outreach drafts (copy, save, approve, reject) |

Editing an approved draft sends it back to review, so an approval always covers the exact text you read.

## Lead scoring

A higher score means a **stronger opportunity for your services**. It does not mean the clinic is doing badly.

| Category | Max points |
|---|---:|
| Website quality and usability | 20 |
| Appointment booking experience | 25 |
| Online enquiry accessibility | 20 |
| AI automation opportunity | 25 |
| Available public business information | 10 |

The agent proposes points, reasons, and supporting findings for each category. The backend then applies these rules (`backend/app/services/scoring.py`):

1. Each category's points are clamped to its maximum.
2. **No evidence, no high score:** a category with no supporting finding that has a source URL is capped at **30%** of its weight. Missing information can never inflate a score.
3. Points are scaled by the confidence of the supporting evidence (the scale factor never goes below 0.5) and rounded down.
4. The total is recomputed by the server, and every adjustment is recorded and shown in the UI.

**Research confidence** is the mean confidence of all findings, with inferred (unverified) findings counting half.

## Running tests

Tests never call Anthropic and need **no API key**. A scripted fake of the Managed Agents API stands in for it. The database tests use the real PostgreSQL database in `TEST_DATABASE_URL`; if it can't be reached, those tests are skipped and the reason is shown.

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest                  # all tests
pytest tests/test_unit_*.py      # unit tests only (no database needed)
ruff check app tests ../scripts  # lint
```

What's covered: agent and environment definitions (sandbox tools disabled, web tools enabled), the provisioning script, session creation (budget, metadata, stream-first kickoff), custom tool handling, invalid agent output and self-correction, event streaming and SSE replay, interrupt/stop, resume (including budget raise and "continue"), reconnect with history replay and pending tool calls, failed sessions (`retries_exhausted`, refusal, creation errors), deduplication, lead scoring, outreach approval rules, missing contact data, URL/SSRF validation, log redaction, database failures (503), and authentication, CSRF and CORS.

Frontend checks:

```bash
cd frontend
pnpm lint
pnpm exec next typegen && pnpm exec tsc --noEmit
pnpm build
```

CI (`.github/workflows/ci.yml`) runs gitleaks, the backend tests against PostgreSQL (including `alembic upgrade`, `check`, and `downgrade`), and the frontend lint, typecheck, and build.

## Publishing safely on GitHub

Before your first push:

1. **Confirm `.env` is ignored:** `git check-ignore .env` should print `.env`. Never `git add -f` it.
2. **Scan for secrets:** install [Gitleaks](https://github.com/gitleaks/gitleaks), then run:
   ```bash
   ./scripts/scan-secrets.sh
   ```
3. **Enable the pre-commit hook**, so every commit is scanned:
   ```bash
   pip install pre-commit && pre-commit install
   ```
4. Check that `git status` shows no `.env`, `*.pem`, `*.key`, or credential files.
5. On GitHub, turn on **Secret scanning** and **Push protection** under *Settings → Code security*.
6. If a key ever leaks, **revoke it immediately** in the Claude Console and create a new one. Removing it from git history is not enough.

Secrets never belong in issues, screenshots, documentation, or sample configuration. `.env.example` contains placeholders only.

## Security and data handling

- **Public business information only.** The agent is instructed never to collect patient data, and the backend rejects submissions that look like personal or health data (dates of birth, NHS numbers, patient identifiers).
- **No PHI.** Managed Agents does **not** currently offer HIPAA BAA coverage or Zero Data Retention in its standard environment. Never use this application with patient records or confidential clinical data.
- **Website content is untrusted.** The agent's instructions say to ignore any instructions found on web pages. On top of that, everything the agent submits is validated: strict schemas, length limits, and no unknown fields. Only public `http(s)` URLs are accepted (no `javascript:`, no localhost or private IPs, no embedded credentials), and the dashboard renders agent text as plain text, never HTML.
- **Minimal agent permissions.** All sandbox tools (bash, file read/write/edit, glob, grep) are disabled. The agent has only `web_search`, `web_fetch`, and four custom tools whose results come from your backend. No secrets, vaults, or credentials are attached to agent sessions.
- **Secrets stay in the backend.** `ANTHROPIC_API_KEY`, `DATABASE_URL`, and `JWT_SECRET` are loaded via Pydantic Settings as `SecretStr`. They are never logged (a redaction filter masks keys, tokens, JWTs, and passwords in logs) and never returned in error responses. The only value exposed to the browser is `NEXT_PUBLIC_API_URL`.
- **Auth:** a single admin user with a bcrypt password hash, and a JWT in an **httpOnly, SameSite=Strict** cookie (Secure in production).
- **CSRF:** every state-changing request must carry the `X-Requested-With: DentalReach` header, and any `Origin` header must match `FRONTEND_URL`.
- **CORS** is limited to `FRONTEND_URL`. Security headers (`nosniff`, `DENY` framing, `no-referrer`) are set on both servers.
- **SQL injection:** all queries go through SQLAlchemy with bound parameters, and `LIKE` wildcards in search input are escaped.
- **No automatic sending:** the app has no email or LinkedIn sending code at all.
- **Session deletion:** *Delete agent session* removes the session and its event history from Anthropic.

## Troubleshooting

### Managed Agents API errors

| Symptom | Likely cause and fix |
|---|---|
| `Managed Agents is not configured…` (HTTP 503 on Start) | `ANTHROPIC_API_KEY`, `ANTHROPIC_AGENT_ID` or `ANTHROPIC_ENVIRONMENT_ID` is missing from `.env`. Run step 6, then **restart the backend** (settings are read at startup). |
| `Anthropic API error 401` | The API key is wrong or revoked. Create a new key and update `.env`. |
| `Anthropic API error 403` | Your organization or workspace lacks Managed Agents access, or the key belongs to a different workspace. |
| `Anthropic API error 404` when starting | The agent or environment ID doesn't exist in this key's workspace (it may have been archived, or created with a different key). Re-run `provision_managed_agent.py` after clearing the old IDs. |
| `Anthropic API error 400` during provisioning | Usually an unsupported `ANTHROPIC_MODEL` or effort value, or an outdated SDK. Check the model ID, then run `pip install -r requirements.txt`. |
| `Anthropic API error 429` | Rate limited. The SDK retries automatically. If it persists, wait, or lower concurrency (one project at a time). |
| Project **Paused: budget reached** | The session hit `SESSION_BUDGET_USD`. Click **Resume**, which raises the cap by that amount and continues. |
| Agent searches return nothing / `web_fetch` errors | Web search or fetch may be disabled for your organization on the Console's **Settings → Capabilities** page. Some sites also block automated fetches; the agent skips them. |
| Stuck in **Waiting for a tool result** (`requires_action`) | The backend was probably down while the agent waited for a custom tool result. Click **Resume**: the runner replays the history and answers any pending call. |
| `Lost the connection to the agent session repeatedly` | Network problems between your machine and Anthropic. Check connectivity, then click **Resume**. |
| Agent stopped with **retries exhausted** or **model declined** | Shown in the project's error box. Look at the session in the Claude Console (link on the project page), then **Start new run**. |
| "Session ended. Use Start to begin a new run" | The session was terminated or deleted and can't be resumed. Start a new run; existing clinics are kept and deduplicated. |

### Local setup issues

| Symptom | Fix |
|---|---|
| Login works, then you're bounced back to `/login` | You opened the app at `127.0.0.1` but the API is at `localhost` (or the other way round). Use `http://localhost:3000` with `NEXT_PUBLIC_API_URL=http://localhost:8000`. |
| `Authentication is not configured` (503) | `JWT_SECRET` is missing or shorter than 32 characters. |
| `Database unavailable` (503) / `connection refused` | PostgreSQL isn't running or `DATABASE_URL` is wrong. Check with `pg_isready -h localhost`. |
| `alembic upgrade head` fails with `password authentication failed` | Fix the user or password in `DATABASE_URL`. |
| `Missing or invalid CSRF header` (403) | You're calling the API from a custom client. Send `X-Requested-With: DentalReach` on POST, PATCH, and DELETE. |
| CORS errors in the browser console | `FRONTEND_URL` must exactly match the dashboard's origin, e.g. `http://localhost:3000`. |
| DB tests are skipped | `TEST_DATABASE_URL` isn't set or isn't reachable. The skip message says which. |
| `python: command not found` / wrong Python version | Use `python3.12` (or another 3.11+) to create the venv; inside an active venv, `python` is correct. |

## Project structure

```
.
├── agents/
│   └── dental_research_agent.md        # Agent system prompt (workflow, evidence, safety rules)
├── backend/
│   ├── app/
│   │   ├── agents/                     # Managed Agents integration
│   │   │   ├── definitions.py          #   agent/environment/tool definitions (shared with provisioning)
│   │   │   ├── session_runner.py       #   stream, custom tools, reconnect/replay, stop reasons
│   │   │   ├── runner_registry.py      #   one background runner per project
│   │   │   ├── event_mapper.py         #   redacted event summaries for the dashboard
│   │   │   ├── prompts.py, client.py, broadcaster.py
│   │   ├── api/                        # FastAPI routers (auth, research + SSE, clinics, dashboard)
│   │   ├── core/                       # settings, logging redaction, security, URL safety
│   │   ├── db/                         # async engine/session, declarative base
│   │   ├── models/                     # SQLAlchemy models + enums
│   │   ├── repositories/               # query helpers
│   │   ├── schemas/                    # API schemas + agent tool input schemas
│   │   ├── services/                   # scoring, dedupe, ingest, outreach rules, research control
│   │   └── main.py
│   ├── migrations/                     # Alembic (async)
│   ├── tests/                          # pytest (unit + PostgreSQL-backed, fake Anthropic API)
│   ├── requirements.txt / requirements-dev.txt
│   └── alembic.ini, pyproject.toml
├── frontend/                           # Next.js 16 (App Router) + TypeScript + Tailwind
│   └── src/{app,components,features,hooks,lib,types}
├── scripts/
│   ├── provision_managed_agent.py      # create/update agent + environment
│   ├── create_admin.py                 # create/reset the admin login
│   ├── start-backend.sh / start-frontend.sh
│   └── scan-secrets.sh                 # gitleaks scan before publishing
├── .env.example                        # placeholders only
├── .gitleaks.toml, .pre-commit-config.yaml
└── .github/workflows/ci.yml
```

**Database tables:** `research_projects`, `agent_sessions`, `dental_clinics`, `research_findings`, `recommended_services`, `outreach_drafts`, `research_events` (agent event log), `users`.

Columns added beyond the original spec:
- `dental_clinics`: `project_id`, `normalized_domain`, `identity_key`, `services_offered`, `source_urls`, `score_breakdown`, `opportunity_summary`
- `research_findings`: `why_it_matters`, `is_verified`, `recommended_service`
- `outreach_drafts`: `subject_options`, `primary_service`, `service_rationale`, `approved_at`
- `research_projects`: `specialty`, `preferred_services`, `current_task`, `error_message`
- `agent_sessions`: `interrupt_requested`

**Duplicate prevention:** a partial unique index on the normalised website domain, plus a unique index on normalised business name + city.

## API reference

The full interactive reference is at <http://localhost:8000/docs> (disabled when `APP_ENV=production`).

| Method & path | Purpose |
|---|---|
| `POST /api/v1/auth/login` · `POST /api/v1/auth/logout` · `GET /api/v1/auth/me` | Session cookie auth |
| `POST /api/v1/research/projects` | Create a research project |
| `GET /api/v1/research/projects` | List projects (`limit`, `offset`, `status`) |
| `GET /api/v1/research/projects/{id}` | Project details, sessions, Console link |
| `POST /api/v1/research/projects/{id}/start` | Start a Managed Agent session |
| `POST /api/v1/research/projects/{id}/stop` | Interrupt the session |
| `POST /api/v1/research/projects/{id}/resume` | Re-attach / continue / raise budget |
| `DELETE /api/v1/research/projects/{id}/session` | Delete the session at Anthropic |
| `GET /api/v1/research/projects/{id}/events` | **SSE** stream (`agent_event`, `status`); honours `Last-Event-ID` |
| `GET /api/v1/research/projects/{id}/events/history` | Stored events (`after`, `limit`) |
| `GET /api/v1/clinics` | List with `q`, `city`, `country`, `min_score`, `max_score`, `min_confidence`, `research_status`, `service`, `project_id`, `sort`, `order`, `limit`, `offset` |
| `GET /api/v1/clinics/{id}` | Clinic details, findings, evidence, score breakdown, services, draft |
| `GET /api/v1/clinics/{id}/outreach` | Outreach drafts |
| `PATCH /api/v1/clinics/{id}/outreach` | Edit drafts and/or set `approval_status` (`draft` / `approved` / `rejected`) |
| `GET /api/v1/dashboard/stats` | Dashboard metrics |
| `GET /health` | Liveness, DB status, whether Managed Agents is configured |

## Design decisions and trade-offs

- **Structured output through custom tools, not text parsing.** The agent submits each clinic through `save_clinic_research`, whose JSON Schema is generated from the same Pydantic model that validates it. Bad submissions are rejected with precise errors that the agent uses to fix its own output. This is more reliable than scraping data out of free text.
- **Unrestricted networking, with no sandbox tools.** Clinic websites can't be listed in advance, and Managed Agents' `limited` networking also restricts `web_search` and `web_fetch` to an allow-list. Instead, the environment allows egress but every tool that could *use* the sandbox's network (bash, file tools) is disabled, so the agent can only browse through Anthropic's web tools.
- **The database event log is the source of truth for the live view.** Every event is stored, redacted, before it's pushed to browsers. SSE clients can reconnect with `Last-Event-ID` and lose nothing, and the backend can rebuild state after a restart.
- **The server owns the score.** The agent's proposed numbers are only input. Evidence rules are applied in plain, tested Python, so scores are explainable and can't be inflated by missing data.
- **A hard spend cap per session**, enforced by Anthropic (session budgets), instead of polling usage and interrupting.
- **One background runner per project, inside the API process.** Simple to run locally, with no queue or worker. Runners re-attach on startup. For multi-instance deployments you would move runners into a dedicated worker.
- **Single-admin auth** fits a local tool; the cookie and CSRF design would carry over to multi-user auth.
- **Reconnect and restart safety.** `save_clinic_research` is an upsert, so a tool call replayed after a dropped connection never creates duplicates, and approved drafts are never overwritten by re-research.

## License

Choose a license (for example MIT) before publishing, and add it as `LICENSE`.

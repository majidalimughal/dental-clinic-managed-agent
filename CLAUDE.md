# CLAUDE.md — working on DentalReach AI

Guidance for AI coding agents and contributors. See README.md for setup.

## Layout
- `backend/`: FastAPI + async SQLAlchemy 2 + Alembic + PostgreSQL. Python 3.11+. Use the venv at `backend/.venv`.
- `frontend/`: Next.js 16 App Router + TypeScript + Tailwind v4, managed with pnpm. Read `frontend/AGENTS.md`. Next.js 16 APIs differ from older versions, so check `frontend/node_modules/next/dist/docs/` before using a Next API.
- `agents/dental_research_agent.md`: the Managed Agent's system prompt.
- `scripts/`: provisioning, admin creation, start scripts, secret scan.

## Commands
```bash
cd backend && .venv/bin/pytest -q                  # tests (DB tests need TEST_DATABASE_URL)
cd backend && .venv/bin/ruff check app tests ../scripts
cd backend && .venv/bin/alembic upgrade head && .venv/bin/alembic check
cd frontend && pnpm lint && pnpm exec next typegen && pnpm exec tsc --noEmit && pnpm build
```

## Rules
- **No Docker.** Everything runs natively.
- **Never commit secrets.** `.env` is git-ignored. Never print or log secrets; use `app.core.logging.redact`. Only `NEXT_PUBLIC_API_URL` may reach the browser.
- **Managed Agents:** only use SDK methods that exist in the pinned `anthropic` version (`client.beta.agents|environments|sessions|sessions.events`). Inspect the installed SDK before adding calls. Agents and environments are created once by `scripts/provision_managed_agent.py`; never call `agents.create()` in the request path. Don't archive or delete agents or environments from code.
- **Agent tool schemas** are generated from the Pydantic models in `backend/app/schemas/agent_tools.py`. After changing them or the prompt, run `python scripts/provision_managed_agent.py --update`.
- **Agent output is untrusted:** validate everything, allow only public http(s) URLs (`app.core.url_safety`), and render text without HTML in the UI.
- **Scores are computed server-side** (`app/services/scoring.py`). Missing evidence must never increase a score.
- **Outreach is never sent automatically.** Don't add sending code.
- **No patient or health data.** Public business information only.
- Model changes need an Alembic migration, and `alembic check` must pass.
- Tests must not call the real Anthropic API. Use `tests/fakes.py`.

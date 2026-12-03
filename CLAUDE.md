# AI Ops Copilot (HackForge starter)
Reusable, production-grade AI hackathon starter (RAG + LangGraph agent + live dashboard + evals), shipped with a swappable sample domain: a manufacturing-line operations copilot for plant engineers.

## Stack
- backend/: Python 3.13, FastAPI, Pydantic v2, uv, pytest, ruff, LangGraph. Run: `cd backend && uv run fastapi dev app/main.py`
- frontend/: React + TypeScript (Vite), Tailwind, shadcn/ui, TanStack Query, Recharts. Run: `cd frontend && npm run dev`
- Data: Supabase (Postgres + pgvector + realtime). Migrations in `supabase/migrations/`.
- AI: provider-agnostic client in `backend/app/ai/` (Gemini dev / Claude or OpenAI demo). `DEMO_MODE` response cache for offline demo.

## Commands
- Backend tests: `cd backend && uv run pytest -q` · lint: `uv run ruff check --fix .`
- Frontend checks: `cd frontend && npm run lint && npx tsc --noEmit`
- Seed demo data: `cd backend && uv run python -m app.cli seed --reset`

## Source of truth
- docs/PROBLEM.md (what & why) → docs/ARCHITECTURE.md, docs/API.md, docs/DATA.md (how) → TODO.md (tasks, status)
- docs/PROBLEM_STATEMENT_RAW.md is the original spec, verbatim. Never edit it.
- API contract changes go through docs/API.md first, then both sides.

## Pipeline
/kickoff → /research → /architect (human approves) → /plan-tasks (human approves) → /build → /verify → /ship-demo → /retro
Git tags `demo-safe-*` mark versions that demo correctly. Never break the latest demo-safe path.

## Project rules
- Domain must stay swappable: domain-specific things live only in seed data, prompts and a domain config file, never in core code.
- `backend/.env` and `frontend/.env` exist and are human-owned: never read or print them; keep the `.env.example` files in sync.
- LLM never writes raw SQL: `query_records` uses parameterized, allow-listed queries only.
- Test data cleanup never goes through the Supabase MCP; use pytest fixtures or a Python script with the app's DB pool (psycopg). The MCP is read-only.

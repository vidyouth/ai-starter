# Problem statement: "AI Ops Copilot" reusable hackathon starter

## Context
We are preparing for a 2-day corporate AI hackathon (Bosch Global Software Technologies, Dec 7-9). The real problem statement is unknown until the day.
We need a **reusable, production-grade starter app** that already contains the architecture most AI hackathon solutions need, fully working and tested, so on the day we only swap the domain (documents, records, prompts, branding) and build the problem-specific parts.

To make it concrete and demo-able, the starter ships with a **sample domain: a manufacturing-line operations copilot** (a plant engineer asks questions about machines, incidents and maintenance manuals). The domain must be swappable by replacing seed data + prompts + a config file, without touching core code.

## Users and core demo flow (must work end to end)
1. Engineer opens the dashboard: KPI cards (open incidents, mean time to repair, top failing machine) + charts, updating live as new telemetry/incident events arrive.
2. Engineer asks in the copilot panel: *"Why does line 3 keep stopping and what should we do?"*
3. The agent visibly works (streamed step timeline): searches manuals (RAG) → queries incident records (structured data) → computes stats → drafts an answer → self-checks it.
4. Answer streams in with **citations** (manual sections) and **data references** (record ids / numbers), plus a confidence indicator.
5. Engineer uploads a new PDF/Markdown manual → it's chunked/embedded → immediately answerable.
6. An evals page shows the agent's score on a golden test set.

## Required layers (build in this order, each must be demo-able)
- **L0 vertical slice:** FastAPI `/health`; Supabase connected; React app shell (sidebar, top bar, dark theme); `/chat` endpoint streaming tokens (SSE) from an LLM through a provider-agnostic client (Gemini default; Claude/OpenAI switchable by env); `DEMO_MODE` response cache.
- **L1 RAG:** document upload (PDF, MD, TXT) → chunk → embed → Supabase pgvector → retrieval with similarity threshold → cited answers; Documents page (list, upload, delete, chunk count).
- **L2 Agent:** LangGraph graph (plan → tools → critic → respond, max-iterations guard) with typed tools: `search_docs`, `query_records` (safe parameterized queries over the records table, never raw SQL from the LLM), `compute_stats`; step events streamed to a UI timeline.
- **L3 Live dashboard + evals:** records table (machines, incidents, telemetry) with seed data; KPI cards + charts; Supabase Realtime pushes new events (a simulator script inserts events every few seconds); eval harness (20+ golden cases, JSONL) runnable from CLI and visible on an Evals page.
- **MZ hardening:** README (≤5 run commands, Mermaid architecture), GitHub Actions CI (ruff, pytest, tsc), docker-compose for backend+frontend, seed script, `DEMO_MODE` offline path verified, docs/DEMO_SCRIPT.md, `docs/SWAP_DOMAIN.md` (exact steps to re-skin for a new problem in < 1 hour).

## Tech constraints (decided)
- Backend: Python 3.13, FastAPI, Pydantic v2, uv, pytest, ruff. LangGraph for the agent.
- Frontend: React + TypeScript (Vite), Tailwind, shadcn/ui, TanStack Query, Recharts, a motion library.
- Data: Supabase cloud (free tier): Postgres + pgvector + Realtime. Schema via SQL migrations in `supabase/migrations/`. No Docker required for dev.
- LLM: Gemini free tier for dev (API key available); Claude/OpenAI via env switch for the demo (~$5 credit each, so be frugal). Embeddings: pick a free/cheap model and fix its dimension in the schema (research the current recommended model).
- Dev machine: Windows 11, Git Bash shell inside Claude Code. Paths with forward slashes.
- Auth: none in the starter (single demo user), but keep a `user_id` column + clean seam to add Supabase Auth later.
- Optional (only if time remains): Langfuse tracing.

## Environment variables (human creates the .env files; Claude must never read them)
- `backend/.env`: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `LLM_PROVIDER=gemini`, `LLM_MODEL`, `LLM_MODEL_CHEAP`, `EMBEDDING_MODEL`, `GEMINI_API_KEY`, `OPENAI_API_KEY` (optional), `ANTHROPIC_API_KEY` (optional), `DEMO_MODE=false`
- `frontend/.env`: `VITE_API_URL=http://localhost:8000`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`
- Keep `backend/.env.example` and `frontend/.env.example` in sync with code.

## Quality bar
- Every endpoint tested (LLM mocked in tests). Evals runnable separately against the real LLM.
- Every screen: loading skeletons, empty and error states; looks polished at 1440px and usable at 390px.
- Core flow p50 latency target: first token < 3s.
- The whole thing must be explainable in an interview: docs/DECISIONS.md records every major choice.

## Non-goals
Multi-tenant auth, payments, i18n, mobile app, Kubernetes, fine-tuning.

## Judging criteria to optimize (for the starter itself)
Works end to end reliably · architecture depth that is genuinely used · visual polish · easy to re-skin on hackathon day.

# PROBLEM: AI Ops Copilot (reusable hackathon starter)

Source: `docs/PROBLEM_STATEMENT_RAW.md` (verbatim spec). Today: 2026-12-02. Hackathon: Bosch Global Software Technologies, Dec 7-9 (2 days).

## 1. Restated problem
**Who hurts:** our hackathon team. In a 2-day event, teams typically burn an estimated 25-40% of build time (roughly 10-16 of ~40 working hours; our estimate, not a sourced figure) on boilerplate: app shell, LLM wiring, streaming, RAG plumbing, deploy, before touching the actual problem. That leaves too little time for depth and polish.
**What we build:** a working, tested starter with the architecture most AI hackathon solutions need (streaming chat, RAG with citations, tool-using agent, live dashboard, evals). It ships with a sample domain, a manufacturing-line ops copilot, that can be swapped through seed data, prompts and one config file.
**Why now:** the real problem statement arrives on Dec 7, so we have about 4-5 days. The sample domain also matters for its own sake: unplanned downtime costs the world's 500 largest companies about $1.4T a year, roughly 11% of their revenue (Siemens "True Cost of Downtime" 2024; confirmed from secondary coverage in docs/RESEARCH.md, exact sentence not checked against the primary PDF). Bosch judges will recognise that pain straight away.

## 2. Requirements
### Explicit (faithful to spec)
- **Demo flow, end to end:** (1) a dashboard with KPI cards (open incidents, MTTR, top failing machine) and charts that update live; (2) the copilot answers "Why does line 3 keep stopping and what should we do?"; (3) a streamed step timeline: search manuals (RAG) → query incident records → compute stats → draft → self-check; (4) the answer comes with **citations** (manual sections), **data references** (record ids/numbers) and a **confidence indicator**; (5) uploading a PDF/MD manual makes it answerable right away; (6) an Evals page shows the score on a golden set.
- **L0:** FastAPI `/health`; Supabase connected; React shell (sidebar, top bar, dark theme); `/chat` SSE token streaming through a provider-agnostic client (Gemini default, Claude/OpenAI chosen by env); `DEMO_MODE` response cache.
- **L1 RAG:** upload PDF/MD/TXT → chunk → embed → pgvector → retrieval with a similarity threshold → cited answers. A Documents page with list, upload, delete and chunk count.
- **L2 Agent:** a LangGraph graph (plan → tools → critic → respond, with a max-iterations guard). Typed tools: `search_docs`, `query_records` (parameterized only, never raw SQL from the LLM), `compute_stats`. Step events stream to a UI timeline.
- **L3:** records tables (machines, incidents, telemetry) with seed data; KPI cards and charts; Supabase Realtime fed by a simulator script; an eval harness (20+ golden cases, JSONL) that runs from the CLI and shows on an Evals page.
- **MZ:** a README (≤5 run commands, Mermaid architecture); GitHub Actions CI (ruff, pytest, tsc); docker-compose; a seed script; a verified offline `DEMO_MODE` path; `docs/DEMO_SCRIPT.md`; `docs/SWAP_DOMAIN.md` (re-skin in under 1 hour).
- **Stack (decided):** Py 3.13/FastAPI/Pydantic v2/uv/pytest/ruff/LangGraph; React+TS/Vite/Tailwind/shadcn/TanStack Query/Recharts/motion; Supabase cloud free tier, with migrations in `supabase/migrations/`; Gemini for dev; an embedding model to be researched, with its dimension fixed in the schema.
- **Quality:** every endpoint tested with the LLM mocked; evals run separately against the real LLM; skeleton, empty and error states on every screen; good at 1440px and usable at 390px; p50 first token under 3s; `docs/DECISIONS.md` records every major choice.
- **Auth:** none, but keep a `user_id` column and a clean seam for adding Supabase Auth later.
- **Non-goals:** multi-tenant auth, payments, i18n, mobile, K8s, fine-tuning.

### Implicit (what engineers and judges at Bosch will assume)
- **The demo cannot fail on stage.** That means deterministic seed data, `DEMO_MODE` and a backup path if venue Wi-Fi or LLM quotas fail.
- **The architecture is real, not decorative.** Every layer is visibly used in the demo flow. Agent steps are real tool calls, not canned text.
- **Trustworthy AI.** Grounded answers with citations, refusal under the similarity threshold, no hallucinated numbers (the critic checks figures against tool output), and safe SQL.
- **Security hygiene.** Secrets only in env, a service key only on the backend, input validation, and upload size and type limits.
- **Scalability story.** It need not be built, only credible: stateless API, Postgres indexes (HNSW), async I/O, and a clear path to auth and multi-tenancy.
- **Swappability that is real.** Grep the core code for "machine" and "line 3": it must find nothing outside the domain pack.

## 3. Judging criteria
**Given (for the starter itself):** works end to end reliably · architecture depth that is genuinely used · visual polish · easy to re-skin on hackathon day.
**Inferred (for Dec 7-9, typical of corporate engineering AI hackathons):** problem fit and business impact · technical depth and soundness · working demo quality · innovation and AI usage · presentation and pitch · feasibility and scalability. The starter should serve all six. Re-skin speed is how it buys time for "problem fit".

## 4. Constraints
- **Time:** about 4-5 days of build before Dec 7. Each layer must be demo-able on its own, so we can stop at any layer.
- **Budget:** Gemini free tier (rate limits matter for running 20+ evals); about $5 each for Claude and OpenAI, so cache aggressively and use `LLM_MODEL_CHEAP` for the critic and planner where possible.
- **Infra:** Supabase free tier (500 MB DB, Realtime quotas, the project pauses after 1 week idle). Docker is not needed for dev. Development is on a Windows 11 laptop in Git Bash.
- **Data:** no real plant data. Seed data must be synthetic but realistic: machines, incidents with failure modes, telemetry, and 3-5 manuals.
- **Team size:** unknown (see Q1).

## 5. Open questions (most decision-changing first)
These are for **you**. The organizers are mostly irrelevant until Dec 7.
1. **Team size and roles.** Solo, or 2-4 people? This decides whether L3 and MZ are fully in scope by Dec 7, or whether we cut docker-compose and the Realtime simulator.
2. **Venue network and API policy.** Can the Bosch venue be assumed to allow outbound calls to Gemini, Anthropic and OpenAI? If unsure, should `DEMO_MODE` cover the *whole* core flow (cached agent steps included), or should we add a local-model option (Ollama)?
3. **Proof of swappability.** Is `SWAP_DOMAIN.md` plus one domain enough, or do we ship a **second domain pack** (e.g. vehicle fleet diagnostics) and switch between them by config?
4. **Supabase project.** Is the project created, with the `vector` extension enabled? What is its **project ref** (Project Settings → General → Project ID)? It is needed for `.mcp.json`.
5. **Hosting for the demo.** Should it run on localhost on your laptop only, or also have a deployed URL (e.g. Render/Fly plus Vercel) as a backup?

## 6. Domain hooks (Bosch)
- **Manufacturing / Industry 4.0:** the sample domain itself. Bosch runs hundreds of plants and sells MES and connected-manufacturing software. A shop-floor copilot over manuals, incidents and telemetry is close to their own daily work.
- **Mobility / automotive:** the same architecture also fits vehicle diagnostics, warranty claims and repair manuals. That makes it the most likely re-skin target on Dec 7.
- **IoT / smart home and building tech:** device telemetry, a live dashboard, and Realtime events from sensors.
- **Energy:** asset-maintenance copilots for heat pumps and HVAC fleets.
→ The "docs + records + telemetry + agent" core fits all four, so the starter is aimed correctly.

## 7. Solution angles
Each is a way to shape the starter. All three meet the spec. They differ in where the extra effort goes.

| Angle | Judge impact | AI depth | Feasible by Dec 7 | Demo wow | Bosch fit | Total |
|---|---|---|---|---|---|---|
| **A. Spec-faithful, layer by layer** | 4 | 4 | 4 | 4 | 4 | **20** |
| **B. Domain-pack first (config-driven everything)** | 4 | 3 | 3 | 4 | 5 | **19** |
| **C. Agent-depth first (trust and evals)** | 5 | 5 | 3 | 4 | 4 | **21** |

**A. Spec-faithful, layer by layer.** Build L0 → L1 → L2 → L3 → MZ exactly as written, with a git tag `demo-safe-*` after each layer. The domain lives in `domain/manufacturing/` (config, seed, prompts, evals), but the dashboard KPIs and tools are written for this domain and parameterized afterwards. Lowest risk, because every day ends with something demo-able. The weakness: swappability gets tested only at the end, so on the real day we may find hidden domain coupling.
*Wow moment:* telemetry events tick the KPI cards live while the agent timeline shows search → query → stats → critic, and the answer lands with clickable citations and record ids.

**B. Domain-pack first.** From L0 on, everything domain-specific comes from a `domain.yaml` pack: entity tables, KPI definitions (as allow-listed parameterized queries), chart specs, tool descriptions, system prompts, eval set and branding. The dashboard and `query_records` are *generated* from config. Ship 2 packs (manufacturing plus fleet diagnostics) to prove it. This gives the best Dec 7 payoff (re-skin in minutes), but it is a generic-framework trap: it costs more upfront and makes the code more abstract.
*Wow moment:* `DOMAIN=fleet`, restart, and the same app becomes a vehicle-diagnostics copilot with new KPIs, docs and evals.

**C. Agent-depth first.** Put the extra effort into the AI layer, so the agent is something we can be proud of: a critic that checks every number in the draft against tool outputs and loops back on a mismatch, confidence computed from retrieval scores plus critic verdict rather than self-reported by the LLM, refusal when evidence is weak, and an eval harness that scores groundedness, citation accuracy and tool choice, with a before/after view that shows what the critic adds. The dashboard stays solid but plain.
*Wow moment:* the critic catches the draft's wrong MTTR figure live on the timeline, re-queries, and corrects it. Then the Evals page shows "critic on: 92% vs off: 71%".

**Recommendation: A as the backbone, plus a thin slice of B and the critic and confidence parts of C.** Keep the domain seam config-driven from L0 (one `domain/` folder, a KPI and tool allow-list in config, no domain strings in core). Make the critic a real number-checker with computed confidence. Skip the second domain pack unless time remains. Why: A keeps every day demo-safe. Without B's seam from day one, a later refactor costs more than the seam does. C's critic is the cheapest feature that impresses engineer judges.

## Chosen angle
**Merge: A as backbone + B's config-driven domain seam from L0 + C's critic and computed confidence.** Decided 2026-12-02.

- **A (backbone):** build L0 → L1 → L2 → L3 → MZ in order; tag `demo-safe-*` after each layer.
- **B (seam only):** all domain specifics (entities, KPI definitions as allow-listed parameterized queries, tool descriptions, prompts, eval set, branding) live in one domain pack plus a config file. No domain strings in core code. The second domain pack is **skipped**; `docs/SWAP_DOMAIN.md` plus the one manufacturing pack is enough proof.
- **C (trust):** the critic checks every number in the draft against tool outputs and loops back on a mismatch. Confidence is computed from retrieval scores plus the critic verdict, never self-reported by the LLM. The agent refuses when evidence is weak.

### Answers to open questions
1. **Team:** built solo now, then used by a 3-4 person team on Dec 7. docker-compose and the live telemetry simulator stay in scope. Docs must let teammates onboard fast.
2. **Network:** the venue has reliable internet, so the demo runs **live** against the LLM APIs. `DEMO_MODE` is a lightweight fallback only: cached responses for the scripted demo questions, to survive rate limits or outages. No full offline replay, no Ollama.
3. **Swappability proof:** swap guide plus one domain pack is enough.
4. **Supabase:** project ref `dfcoltjwhzvrsmlarfxu` (set in `.mcp.json`). The `vector` extension is not enabled yet, so the first migration runs `create extension if not exists vector`.
5. **Hosting:** localhost only. A deployed backup URL is a stretch task in MZ.

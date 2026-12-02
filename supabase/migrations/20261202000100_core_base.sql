-- core_base: vector extension, set_updated_at(), llm_cache, agent_runs
-- Layer: core (DATA.md §1, §2.1, §3). Both tables are backend-only: RLS on, no grants, no policies.

create extension if not exists vector with schema extensions;

-- Shared trigger function. Empty search_path keeps it safe from search_path hijacking (Supabase advisor).
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- llm_cache: call-level LLM response cache (LLM_CACHE modes, DEMO_MODE, evals)
create table public.llm_cache (
  key            text primary key,
  provider       text not null,
  model          text not null,
  purpose        text not null,
  prompt_version text not null,
  response       jsonb not null,
  usage          jsonb,
  hit_count      int not null default 0,
  last_hit_at    timestamptz,
  created_at     timestamptz not null default now()
);

create index llm_cache_created_at_idx on public.llm_cache (created_at);

alter table public.llm_cache enable row level security;
revoke all on table public.llm_cache from anon, authenticated;

-- agent_runs: one row per chat or eval run; trace store behind /api/runs
create table public.agent_runs (
  id               uuid primary key default gen_random_uuid(),
  user_id          uuid,
  source           text not null check (source in ('chat', 'eval')),
  question         text not null,
  mode             text not null check (mode in ('direct', 'rag', 'agent')),
  options          jsonb not null default '{}',
  provider         text not null,
  model            text not null,
  model_cheap      text not null,
  status           text not null check (status in ('running', 'ok', 'error', 'cancelled')),
  refused          boolean not null default false,
  answer           text,
  final            jsonb,
  events           jsonb not null default '[]',
  confidence       real,
  confidence_band  text,
  critic_verdict   text,
  iterations       smallint not null default 0,
  latency_ms       int,
  first_token_ms   int,
  usage            jsonb,
  demo_replay      boolean not null default false,
  error            text,
  created_at       timestamptz not null default now()
);

create index agent_runs_created_at_idx on public.agent_runs (created_at desc);
create index agent_runs_source_created_at_idx on public.agent_runs (source, created_at desc);

alter table public.agent_runs enable row level security;
revoke all on table public.agent_runs from anon, authenticated;

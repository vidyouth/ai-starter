-- core_evals: eval_runs, eval_results
-- Layer: core (DATA.md §2.1, §3). Browser-readable + Realtime (live eval progress).
-- After this file nothing else in the plan touches the schema.

create table public.eval_runs (
  id             uuid primary key default gen_random_uuid(),
  batch_id       uuid not null,
  variant        text not null check (variant in ('critic_on', 'critic_off')),
  status         text not null check (status in ('queued', 'running', 'done', 'failed')),
  domain         text not null,
  provider       text not null,
  model          text not null,
  model_cheap    text not null,
  golden_version text not null,
  total          int not null default 0,
  completed      int not null default 0,
  passed         int not null default 0,
  metrics        jsonb,
  started_at     timestamptz,
  finished_at    timestamptz,
  error          text,
  user_id        uuid,
  created_at     timestamptz not null default now()
);

create index eval_runs_created_at_idx on public.eval_runs (created_at desc);
create index eval_runs_batch_idx on public.eval_runs (batch_id);

create table public.eval_results (
  id             bigint generated always as identity primary key,
  eval_run_id    uuid not null references public.eval_runs (id) on delete cascade,
  case_id        text not null,
  passed         boolean not null,
  scores         jsonb not null,
  answer         text,
  refused        boolean not null default false,
  confidence     real,
  latency_ms     int,
  first_token_ms int,
  agent_run_id   uuid references public.agent_runs (id) on delete set null,
  error          text,
  created_at     timestamptz not null default now(),
  unique (eval_run_id, case_id)
);

create index eval_results_agent_run_idx on public.eval_results (agent_run_id);

alter table public.eval_runs enable row level security;
revoke all on table public.eval_runs from anon, authenticated;
grant select on table public.eval_runs to anon, authenticated;
create policy "eval_runs_select_public" on public.eval_runs for select to anon, authenticated using (true);

alter table public.eval_results enable row level security;
revoke all on table public.eval_results from anon, authenticated;
grant select on table public.eval_results to anon, authenticated;
create policy "eval_results_select_public" on public.eval_results for select to anon, authenticated using (true);

alter publication supabase_realtime add table public.eval_runs;
alter publication supabase_realtime add table public.eval_results;

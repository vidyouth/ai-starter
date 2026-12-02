-- core_live: kpi_snapshots (written by the KPI refresher and the seed backfill)
-- Layer: core (DATA.md §2.1, §3). Browser-readable + Realtime.

create table public.kpi_snapshots (
  id         bigint generated always as identity primary key,
  kpi_key    text not null,
  value      double precision,
  label      text,
  as_of      timestamptz not null,
  created_at timestamptz not null default now()
);

create index kpi_snapshots_key_as_of_idx on public.kpi_snapshots (kpi_key, as_of desc);

alter table public.kpi_snapshots enable row level security;
revoke all on table public.kpi_snapshots from anon, authenticated;
grant select on table public.kpi_snapshots to anon, authenticated;
create policy "kpi_snapshots_select_public" on public.kpi_snapshots
  for select to anon, authenticated using (true);
alter publication supabase_realtime add table public.kpi_snapshots;

-- domain_manufacturing: machines, failure_codes, incidents (+ incident_seq), telemetry
-- Layer: DOMAIN PACK (DATA.md §2.2, §3). To swap domains, add a new *_domain_<id>.sql that drops these.
-- Browser-readable (select only). Realtime: incidents and machines. telemetry is NOT published (volume).

create table public.machines (
  id          text primary key check (id ~ '^[A-Z]{3}-\d{3}$'),
  name        text not null,
  type        text not null check (type in ('filler', 'capper', 'labeler', 'conveyor', 'case_packer', 'inspection_camera')),
  line        smallint not null check (line between 1 and 9),
  vendor      text,
  model       text,
  install_date date,
  status      text not null default 'running' check (status in ('running', 'degraded', 'down', 'maintenance')),
  criticality smallint not null default 2 check (criticality between 1 and 3),
  created_at  timestamptz not null default now()
);

create index machines_line_idx on public.machines (line);

create table public.failure_codes (
  code               text primary key,
  machine_type       text,
  category           text not null check (category in ('mechanical', 'electrical', 'pneumatic', 'sensor', 'control', 'quality')),
  description        text not null,
  typical_mttr_min   int not null,
  precursor_signal   text,
  manual_ref         text,
  created_at         timestamptz not null default now()
);

create sequence public.incident_seq start with 1001;

create table public.incidents (
  id           text primary key default ('INC-' || nextval('public.incident_seq')),
  machine_id   text not null references public.machines (id),
  failure_code text not null references public.failure_codes (code),
  severity     smallint not null check (severity between 1 and 4),
  status       text not null check (status in ('open', 'resolved')),
  started_at   timestamptz not null,
  resolved_at  timestamptz check (resolved_at is null or resolved_at >= started_at),
  downtime_min numeric(8,1) generated always as (
    round((extract(epoch from (resolved_at - started_at)) / 60)::numeric, 1)
  ) stored,
  description  text not null,
  root_cause   text,
  resolution   text,
  source       text not null default 'seed' check (source in ('seed', 'sim')),
  user_id      uuid,
  created_at   timestamptz not null default now()
);

alter sequence public.incident_seq owned by public.incidents.id;

create index incidents_machine_started_idx on public.incidents (machine_id, started_at desc);
create index incidents_started_idx on public.incidents (started_at desc);
create index incidents_open_idx on public.incidents (status) where status = 'open';

create table public.telemetry (
  id         bigint generated always as identity primary key,
  ts         timestamptz not null,
  machine_id text not null references public.machines (id),
  signal     text not null,
  value      double precision not null,
  source     text not null default 'seed',
  created_at timestamptz not null default now()
);

create index telemetry_machine_signal_ts_idx on public.telemetry (machine_id, signal, ts desc);

-- RLS + GRANT: browser may read all four tables, never write.
alter table public.machines enable row level security;
revoke all on table public.machines from anon, authenticated;
grant select on table public.machines to anon, authenticated;
create policy "machines_select_public" on public.machines for select to anon, authenticated using (true);

alter table public.failure_codes enable row level security;
revoke all on table public.failure_codes from anon, authenticated;
grant select on table public.failure_codes to anon, authenticated;
create policy "failure_codes_select_public" on public.failure_codes for select to anon, authenticated using (true);

alter table public.incidents enable row level security;
revoke all on table public.incidents from anon, authenticated;
grant select on table public.incidents to anon, authenticated;
create policy "incidents_select_public" on public.incidents for select to anon, authenticated using (true);

alter table public.telemetry enable row level security;
revoke all on table public.telemetry from anon, authenticated;
grant select on table public.telemetry to anon, authenticated;
create policy "telemetry_select_public" on public.telemetry for select to anon, authenticated using (true);

alter publication supabase_realtime add table public.incidents;
alter publication supabase_realtime add table public.machines;

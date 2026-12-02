-- core_rag: documents, doc_chunks (+ HNSW), documents in the Realtime publication
-- Layer: core (DATA.md §2.1, §3). documents: browser-readable + Realtime. doc_chunks: backend-only.

create table public.documents (
  id              uuid primary key default gen_random_uuid(),
  title           text not null,
  slug            text not null unique,
  filename        text not null,
  mime_type       text not null,
  size_bytes      int not null check (size_bytes <= 10485760),
  sha256          text not null unique,
  status          text not null default 'processing' check (status in ('processing', 'ready', 'failed')),
  error           text,
  page_count      int,
  chunk_count     int not null default 0,
  source          text not null default 'upload' check (source in ('seed', 'upload')),
  embedding_model text not null,
  user_id         uuid,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);

create index documents_created_at_idx on public.documents (created_at desc);

create trigger documents_set_updated_at
  before update on public.documents
  for each row execute function public.set_updated_at();

alter table public.documents enable row level security;
revoke all on table public.documents from anon, authenticated;
grant select on table public.documents to anon, authenticated;
create policy "documents_select_public" on public.documents
  for select to anon, authenticated using (true);
alter publication supabase_realtime add table public.documents;

create table public.doc_chunks (
  id              uuid primary key default gen_random_uuid(),
  doc_id          uuid not null references public.documents (id) on delete cascade,
  chunk_idx       int not null,
  page            int,
  heading_path    text[] not null default '{}',
  content         text not null,
  char_count      int not null,
  embedding       extensions.vector(1536) not null,
  embedding_model text not null,
  user_id         uuid,
  created_at      timestamptz not null default now()
);

create unique index doc_chunks_doc_idx on public.doc_chunks (doc_id, chunk_idx);
create index doc_chunks_embedding_hnsw on public.doc_chunks
  using hnsw (embedding extensions.vector_cosine_ops) with (m = 16, ef_construction = 64);

-- Backend-only: RLS on, no grants, no policies.
alter table public.doc_chunks enable row level security;
revoke all on table public.doc_chunks from anon, authenticated;

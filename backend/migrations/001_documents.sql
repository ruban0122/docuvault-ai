-- Tables for documents and their searchable chunks.
create extension if not exists vector;

create table if not exists documents (
    id bigint generated always as identity primary key,
    filename text not null unique,
    pages int not null,
    created_at timestamptz not null default now()
);

create table if not exists chunks (
    id bigint generated always as identity primary key,
    document_id bigint not null references documents(id) on delete cascade,
    page int not null,
    text text not null,
    embedding vector(384) not null  -- all-MiniLM-L6-v2 makes 384 numbers per text
);

-- HNSW = an index that finds nearest vectors fast without comparing every row.
create index if not exists chunks_embedding_idx
    on chunks using hnsw (embedding vector_cosine_ops);

-- Supabase also exposes tables through a public web API. With row level security
-- on and no policies, that API can read nothing; only our backend can.
alter table documents enable row level security;
alter table chunks enable row level security;

-- Saved chats. A conversation belongs to one user; messages belong to a conversation.
create table if not exists conversations (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null,
    title text not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists conversations_user_idx on conversations (user_id, updated_at desc);

create table if not exists messages (
    id bigint generated always as identity primary key,
    conversation_id uuid not null references conversations(id) on delete cascade,
    role text not null check (role in ('user', 'assistant')),
    content text not null,
    citations jsonb not null default '[]',  -- the sources shown under an answer
    created_at timestamptz not null default now()
);
create index if not exists messages_conversation_idx on messages (conversation_id, id);

alter table conversations enable row level security;
alter table messages enable row level security;

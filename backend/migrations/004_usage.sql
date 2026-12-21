-- Daily counters that cap how much each user (and the whole app) can use,
-- so public visitors cannot use up the free Gemini quota.
create table if not exists usage (
    user_id text not null,        -- a user's id, or 'everyone' for the app-wide total
    day date not null,            -- UTC day; counters start fresh each day
    kind text not null,           -- 'question' or 'upload'
    count int not null,
    primary key (user_id, day, kind)
);
alter table usage enable row level security;

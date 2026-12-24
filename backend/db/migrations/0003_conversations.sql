-- Saved chats (Milestone 5): one row per conversation, one row per message.
--
-- Security model: Row Level Security limits every user to their own rows. The backend
-- connects as the database owner (which bypasses RLS), so for these tables it switches to
-- the restricted `authenticated` role and sets the user's JWT claims inside a transaction
-- (see app/history.py). RLS therefore applies to our own server code too, and to
-- Supabase's Data API if it is ever used directly.

create table public.conversations (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null default auth.uid() references auth.users (id) on delete cascade,
    title       text not null check (char_length(title) between 1 and 120),
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

-- The sidebar lists a user's chats newest first.
create index conversations_user_updated_idx on public.conversations (user_id, updated_at desc);

create table public.messages (
    id               bigint generated always as identity primary key,
    conversation_id  uuid not null references public.conversations (id) on delete cascade,
    -- Copied from the conversation so the policies are a simple column check (fast, and
    -- no join inside every policy evaluation).
    user_id          uuid not null default auth.uid() references auth.users (id) on delete cascade,
    role             text not null check (role in ('user', 'assistant')),
    content          text not null check (char_length(content) <= 20000),
    sources          jsonb not null default '[]'::jsonb,  -- the `sources` event, for citation chips
    cited            smallint[] not null default '{}',     -- source numbers the answer cited
    created_at       timestamptz not null default now()
);

create index messages_conversation_idx on public.messages (conversation_id, id);

alter table public.conversations enable row level security;
alter table public.messages      enable row level security;

-- `(select auth.uid())` is evaluated once per query instead of once per row.
create policy "Users manage their own conversations"
    on public.conversations
    for all
    to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

create policy "Users read their own messages"
    on public.messages
    for select
    to authenticated
    using (user_id = (select auth.uid()));

create policy "Users delete their own messages"
    on public.messages
    for delete
    to authenticated
    using (user_id = (select auth.uid()));

-- Inserting a message also requires owning the conversation it goes into.
create policy "Users add messages to their own conversations"
    on public.messages
    for insert
    to authenticated
    with check (
        user_id = (select auth.uid())
        and exists (
            select 1 from public.conversations c
            where c.id = conversation_id and c.user_id = (select auth.uid())
        )
    );

-- Messages are never edited, so there is no update policy (updates are denied).

-- Table privileges: signed-in users only (RLS then filters rows); guests get nothing.
revoke all on public.conversations, public.messages from public, anon;
grant select, insert, update, delete on public.conversations to authenticated;
grant select, insert, delete on public.messages to authenticated;
grant usage on sequence public.messages_id_seq to authenticated;

-- Conversacion con el asistente, compartida entre la web y Telegram.
create table public.assistant_messages (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.users (id) on delete cascade,
    role text not null check (role in ('user', 'assistant')),
    content text not null check (char_length(content) between 1 and 8000),
    -- Lo que el asistente creo o cambio con este mensaje, para poder deshacerlo.
    actions jsonb not null default '[]'
        check (jsonb_typeof(actions) = 'array'),
    undone boolean not null default false,
    created_at timestamptz not null default now()
);

create index assistant_messages_user_created_idx
    on public.assistant_messages (user_id, created_at desc);

alter table public.assistant_messages enable row level security;

revoke all on public.assistant_messages from anon, authenticated;
grant select, insert, update, delete
    on public.assistant_messages to authenticated, service_role;

create policy assistant_messages_select_own on public.assistant_messages
    for select to authenticated using (user_id = (select auth.uid()));
create policy assistant_messages_insert_own on public.assistant_messages
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy assistant_messages_update_own on public.assistant_messages
    for update to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
create policy assistant_messages_delete_own on public.assistant_messages
    for delete to authenticated using (user_id = (select auth.uid()));

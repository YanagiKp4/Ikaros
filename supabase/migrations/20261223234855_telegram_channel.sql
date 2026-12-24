-- Agrega Telegram como canal y guarda el chat vinculado de cada usuario.
alter table public.reminders
    drop constraint if exists reminders_channel_check;

alter table public.reminders
    add constraint reminders_channel_check
        check (channel in ('in_app', 'email', 'whatsapp', 'push', 'telegram'));

-- Solo el worker escribe chat_id. Si un usuario pudiera hacerlo, podria
-- enviar mensajes al chat de otra persona.
create table public.telegram_accounts (
    user_id uuid primary key references public.users (id) on delete cascade,
    chat_id bigint not null unique,
    linked_at timestamptz not null default now()
);

-- Codigo temporal del enlace t.me/<bot>?start=<codigo>. Se guarda su hash.
create table public.telegram_link_codes (
    user_id uuid primary key references public.users (id) on delete cascade,
    code_hash text not null unique,
    expires_at timestamptz not null
);

alter table public.telegram_accounts enable row level security;
alter table public.telegram_link_codes enable row level security;

revoke all on public.telegram_accounts, public.telegram_link_codes
    from anon, authenticated;
grant select, delete on public.telegram_accounts to authenticated;
grant select, insert, update, delete on public.telegram_link_codes
    to authenticated;
grant select, insert, update, delete
    on public.telegram_accounts, public.telegram_link_codes to service_role;

create policy telegram_accounts_select_own on public.telegram_accounts
    for select to authenticated using (user_id = (select auth.uid()));
create policy telegram_accounts_delete_own on public.telegram_accounts
    for delete to authenticated using (user_id = (select auth.uid()));

create policy telegram_link_codes_select_own on public.telegram_link_codes
    for select to authenticated using (user_id = (select auth.uid()));
create policy telegram_link_codes_insert_own on public.telegram_link_codes
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy telegram_link_codes_update_own on public.telegram_link_codes
    for update to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
create policy telegram_link_codes_delete_own on public.telegram_link_codes
    for delete to authenticated using (user_id = (select auth.uid()));

-- Reintentos listos para procesar.
create index reminders_retry_due_idx on public.reminders (next_retry_at)
    where status = 'failed' and delivery_failure_class = 'retryable';

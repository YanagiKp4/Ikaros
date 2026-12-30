-- Permiso de solo lectura para el calendario y el correo de Google de cada usuario.
-- Este permiso no sirve sin GOOGLE_CLIENT_SECRET, que solo esta en el servidor.
create table public.google_accounts (
    user_id uuid primary key references public.users (id) on delete cascade,
    email text not null,
    refresh_token text not null,
    linked_at timestamptz not null default now()
);

alter table public.google_accounts enable row level security;

revoke all on public.google_accounts from anon, authenticated;
grant select, insert, update, delete on public.google_accounts to authenticated;
-- El bot de Telegram lo lee, y lo borra si Google ya no lo acepta.
grant select, delete on public.google_accounts to service_role;

create policy google_accounts_select_own on public.google_accounts
    for select to authenticated using (user_id = (select auth.uid()));
create policy google_accounts_insert_own on public.google_accounts
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy google_accounts_update_own on public.google_accounts
    for update to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
create policy google_accounts_delete_own on public.google_accounts
    for delete to authenticated using (user_id = (select auth.uid()));

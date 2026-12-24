-- Notas personales. Basta con el titulo o con el texto, pero no pueden faltar los dos.
create table public.notes (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.users (id) on delete cascade,
    title text not null default '' check (char_length(title) <= 100),
    content text not null default '' check (char_length(content) <= 20000),
    pinned boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint notes_not_blank check ((title || content) ~ '\S')
);

create index notes_user_updated_idx on public.notes (user_id, updated_at desc);

-- Solo cuenta como edicion cambiar el texto: fijar una nota no cambia su fecha.
create trigger notes_set_updated_at before update of title, content on public.notes
    for each row execute function public.set_updated_at();

alter table public.notes enable row level security;

revoke all on public.notes from anon, authenticated;
grant select, insert, update, delete on public.notes to authenticated;

create policy notes_select_own on public.notes
    for select to authenticated using (user_id = (select auth.uid()));
create policy notes_insert_own on public.notes
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy notes_update_own on public.notes
    for update to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
create policy notes_delete_own on public.notes
    for delete to authenticated using (user_id = (select auth.uid()));

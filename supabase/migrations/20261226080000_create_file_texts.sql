-- Lo que Ikaros entendio de cada archivo: la transcripcion de un audio, el texto y la
-- descripcion de una imagen o el texto de un documento. Va aparte porque una fila de
-- files no se modifica nunca.
create table public.file_texts (
    file_id uuid primary key references public.files (id) on delete cascade,
    user_id uuid not null references public.users (id) on delete cascade,
    status text not null default 'pending'
        check (status in ('pending', 'ready', 'empty', 'failed', 'unsupported')),
    -- Una o dos frases que dicen que es.
    summary text not null default '' check (char_length(summary) <= 1000),
    content text not null default '' check (char_length(content) <= 100000),
    attempts smallint not null default 0,
    -- Desde cuando lo puede leer el worker. El minuto inicial deja que lo lea antes
    -- quien lo recibio; tambien lo reserva durante una lectura y espera al dia
    -- siguiente si se acabo la cuota gratuita.
    read_after timestamptz not null default now() + interval '1 minute',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index file_texts_pending_idx on public.file_texts (read_after)
    where status = 'pending';
create index file_texts_user_idx on public.file_texts (user_id);

alter table public.file_texts enable row level security;

revoke all on public.file_texts from anon, authenticated;
grant select, update on public.file_texts to authenticated, service_role;

create policy file_texts_select_own on public.file_texts
    for select to authenticated using (user_id = (select auth.uid()));
create policy file_texts_update_own on public.file_texts
    for update to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

-- Todo archivo queda pendiente de leer desde que se guarda, venga de donde venga.
create function private.add_file_text()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    insert into public.file_texts (file_id, user_id) values (new.id, new.user_id);
    return new;
end;
$$;

revoke execute on function private.add_file_text() from public, anon, authenticated;

create trigger files_add_text after insert on public.files
    for each row execute function private.add_file_text();

insert into public.file_texts (file_id, user_id) select id, user_id from public.files;

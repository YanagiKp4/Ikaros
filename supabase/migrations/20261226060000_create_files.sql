-- Archivos personales. El contenido vive en un bucket privado de Supabase Storage, en
-- <user_id>/<id>, y aqui quedan sus datos. Un archivo guardado no se modifica: el
-- respaldo cuenta con eso para copiar cada uno una sola vez.
insert into storage.buckets (id, name, public, file_size_limit)
values ('files', 'files', false, 50000000);

create table public.files (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.users (id) on delete cascade,
    name text not null check (char_length(name) between 1 and 255),
    mime_type text not null check (char_length(mime_type) <= 255),
    size bigint not null check (size > 0),
    -- El texto que acompana al archivo en Telegram.
    caption text check (char_length(caption) <= 4096),
    source text not null default 'web' check (source in ('web', 'telegram')),
    -- <chat>:<mensaje>. Telegram repite un aviso si la respuesta tarda.
    telegram_message text unique,
    created_at timestamptz not null default now()
);

create index files_user_created_idx on public.files (user_id, created_at desc);

alter table public.files enable row level security;

revoke all on public.files from anon, authenticated;
grant select, insert, delete on public.files to authenticated;
grant select, insert, delete on public.files to service_role;

create policy files_select_own on public.files
    for select to authenticated using (user_id = (select auth.uid()));
create policy files_insert_own on public.files
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy files_delete_own on public.files
    for delete to authenticated using (user_id = (select auth.uid()));

-- Espacio ocupado en todo el proyecto y tope propio, por debajo del 1 GB gratuito.
-- Necesita security definer: el limite es del proyecto y no de cada usuario.
create function public.storage_usage()
returns table (used bigint, total bigint)
language sql stable security definer set search_path = ''
as $$
    select coalesce(sum((metadata ->> 'size')::bigint), 0)::bigint, 900000000::bigint
    from storage.objects;
$$;

revoke execute on function public.storage_usage() from public, anon;
grant execute on function public.storage_usage() to authenticated, service_role;

create policy files_objects_select_own on storage.objects
    for select to authenticated
    using (
        bucket_id = 'files'
        and (storage.foldername(name))[1] = (select auth.uid())::text
    );
create policy files_objects_insert_own on storage.objects
    for insert to authenticated
    with check (
        bucket_id = 'files'
        and (storage.foldername(name))[1] = (select auth.uid())::text
        and (select used < total from public.storage_usage())
    );
create policy files_objects_delete_own on storage.objects
    for delete to authenticated
    using (
        bucket_id = 'files'
        and (storage.foldername(name))[1] = (select auth.uid())::text
    );

-- El respaldo entra a la base solo para leer, y con eso no puede descargar archivos.
-- Lee esta clave y se la muestra a la API, que le da un enlace temporal por archivo.
-- Asi GitHub no necesita ningun secreto nuevo ni permiso para escribir.
create schema private;

create table private.backup_token (
    token text not null default encode(extensions.gen_random_bytes(32), 'hex')
);
insert into private.backup_token default values;
alter table private.backup_token enable row level security;

create function public.is_backup_token(candidate text)
returns boolean
language sql stable security definer set search_path = ''
as $$
    select exists (select from private.backup_token where token = candidate);
$$;

revoke execute on function public.is_backup_token(text)
    from public, anon, authenticated;
grant execute on function public.is_backup_token(text) to service_role;

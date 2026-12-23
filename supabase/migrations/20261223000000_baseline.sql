-- Esquema real de la base de IKAROS al 2026-12-23. Ya esta aplicado en la base
-- actual; solo se ejecuta al crear una base nueva.

create function public.set_updated_at() returns trigger
language plpgsql set search_path to 'public' as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

create function public.handle_new_auth_user() returns trigger
language plpgsql security definer set search_path to 'public' as $$
declare
    full_name_value text;
begin
    if new.email is null or btrim(new.email) = '' then
        raise exception 'Auth user email is required';
    end if;

    full_name_value := nullif(btrim(new.raw_user_meta_data ->> 'full_name'), '');

    if full_name_value is null then
        raise exception 'Auth user full_name is required';
    end if;

    insert into public.users (id, email, full_name)
    values (new.id, new.email, full_name_value);

    return new;
end;
$$;

create table public.users (
    id uuid primary key references auth.users (id) on delete cascade,
    email text not null unique,
    full_name text not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table public.profiles (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null unique references public.users (id) on delete cascade,
    avatar_url text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table public.tasks (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.users (id) on delete cascade,
    title text not null,
    description text,
    status text not null default 'pending'
        check (status in ('pending', 'completed')),
    priority text not null default 'medium'
        check (priority in ('low', 'medium', 'high')),
    due_date timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table public.reminders (
    id uuid primary key default gen_random_uuid(),
    task_id uuid not null references public.tasks (id) on delete cascade,
    user_id uuid not null references public.users (id) on delete cascade,
    remind_at timestamptz not null,
    status text not null default 'pending'
        check (status in ('pending', 'processing', 'sent', 'failed', 'cancelled')),
    channel text not null default 'in_app'
        check (channel in ('in_app', 'email', 'whatsapp', 'push')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    delivery_outcome text check (
        delivery_outcome is null
        or delivery_outcome in ('unknown', 'confirmed', 'failed')
    ),
    delivery_result_at timestamptz,
    retry_count integer not null default 0 check (retry_count >= 0),
    next_retry_at timestamptz,
    delivery_failure_class text check (
        delivery_failure_class is null
        or delivery_failure_class in ('retryable', 'permanent')
    ),
    delivery_error_code text,
    claim_token uuid,
    lease_expires_at timestamptz,
    constraint reminders_task_schedule_unique unique (task_id, remind_at, channel)
);

create index tasks_user_id_idx on public.tasks (user_id);
create index tasks_user_status_idx on public.tasks (user_id, status);
create index tasks_user_due_date_idx on public.tasks (user_id, due_date);
create index reminders_pending_due_idx on public.reminders (remind_at)
    where status = 'pending';
create index reminders_status_due_idx on public.reminders (status, remind_at);
create index reminders_task_idx on public.reminders (task_id);
create index reminders_user_idx on public.reminders (user_id);

create trigger users_set_updated_at before update on public.users
    for each row execute function public.set_updated_at();
create trigger profiles_set_updated_at before update on public.profiles
    for each row execute function public.set_updated_at();
create trigger tasks_set_updated_at before update on public.tasks
    for each row execute function public.set_updated_at();
create trigger reminders_set_updated_at before update on public.reminders
    for each row execute function public.set_updated_at();
create trigger ikaros_on_auth_user_created after insert on auth.users
    for each row execute function public.handle_new_auth_user();

alter table public.users enable row level security;
alter table public.profiles enable row level security;
alter table public.tasks enable row level security;
alter table public.reminders enable row level security;

create policy users_select_own on public.users
    for select to authenticated using (id = (select auth.uid()));
create policy users_update_own on public.users
    for update to authenticated
    using (id = (select auth.uid())) with check (id = (select auth.uid()));
create policy users_insert_blocked on public.users
    for insert to authenticated with check (false);
create policy users_delete_blocked on public.users
    for delete to authenticated using (false);

create policy profiles_select_own on public.profiles
    for select to authenticated using (user_id = (select auth.uid()));
create policy profiles_insert_own on public.profiles
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy profiles_update_own on public.profiles
    for update to authenticated using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
create policy profiles_delete_own on public.profiles
    for delete to authenticated using (user_id = (select auth.uid()));

create policy tasks_select_own on public.tasks
    for select to authenticated using (user_id = (select auth.uid()));
create policy tasks_insert_own on public.tasks
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy tasks_update_own on public.tasks
    for update to authenticated using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));
create policy tasks_delete_own on public.tasks
    for delete to authenticated using (user_id = (select auth.uid()));

create policy reminders_select_own on public.reminders
    for select to authenticated using (user_id = (select auth.uid()));
create policy reminders_insert_own on public.reminders
    for insert to authenticated with check (
        user_id = (select auth.uid())
        and exists (
            select 1 from public.tasks
            where tasks.id = reminders.task_id
              and tasks.user_id = (select auth.uid())
        )
    );
create policy reminders_update_own on public.reminders
    for update to authenticated using (user_id = (select auth.uid()))
    with check (
        user_id = (select auth.uid())
        and exists (
            select 1 from public.tasks
            where tasks.id = reminders.task_id
              and tasks.user_id = (select auth.uid())
        )
    );
create policy reminders_delete_own on public.reminders
    for delete to authenticated using (user_id = (select auth.uid()));

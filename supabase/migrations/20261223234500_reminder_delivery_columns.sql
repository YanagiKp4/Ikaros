-- Columnas que el worker usa para guardar el resultado de cada envio y
-- programar los reintentos.
alter table public.reminders
    add column if not exists delivery_outcome text,
    add column if not exists delivery_result_at timestamptz,
    add column if not exists delivery_failure_class text,
    add column if not exists delivery_error_code text,
    add column if not exists retry_count integer not null default 0,
    add column if not exists next_retry_at timestamptz;

alter table public.reminders
    drop constraint if exists reminders_delivery_outcome_check,
    drop constraint if exists reminders_delivery_failure_class_check,
    drop constraint if exists reminders_retry_count_check;

alter table public.reminders
    add constraint reminders_delivery_outcome_check
        check (delivery_outcome in ('unknown', 'confirmed', 'failed')),
    add constraint reminders_delivery_failure_class_check
        check (delivery_failure_class in ('retryable', 'permanent')),
    add constraint reminders_retry_count_check
        check (retry_count >= 0);

-- Reintentos listos para procesar.
create index if not exists reminders_retry_due_idx
    on public.reminders (next_retry_at)
    where status = 'failed' and delivery_failure_class = 'retryable';

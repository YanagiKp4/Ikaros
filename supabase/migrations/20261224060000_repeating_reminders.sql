-- Un recordatorio que se repite es una fila por aviso. Solo la fila del proximo
-- aviso lleva `repeat`; al vencer, el worker crea la siguiente y lo vacia.
alter table public.reminders
    add column repeat text
        check (repeat in ('daily', 'weekly', 'monthly')),
    add column time_zone text,
    -- Dia elegido para los avisos mensuales: el 31 pasa a 28 en febrero y
    -- vuelve a 31 en marzo.
    add column repeat_day smallint check (repeat_day between 1 and 31),
    add constraint reminders_repeat_fields_check check (
        repeat is null or (time_zone is not null and repeat_day is not null)
    );

create index reminders_repeat_due_idx on public.reminders (remind_at)
    where repeat is not null;

ALTER TABLE public.reminders
    ADD COLUMN delivery_started_at timestamptz NULL;

ALTER TABLE public.reminders
    ADD COLUMN terminal_reason text NULL;

ALTER TABLE public.reminders
    ADD CONSTRAINT reminders_terminal_reason_check
    CHECK (
        terminal_reason IS NULL
        OR terminal_reason = ANY (
            ARRAY['permanent_failure'::text, 'retry_exhausted'::text]
        )
    );

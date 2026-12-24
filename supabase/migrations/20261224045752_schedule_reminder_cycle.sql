-- Cada minuto pide a la API publicada que envie los reminders pendientes.
create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

select cron.schedule(
    'run-reminder-cycle',
    '* * * * *',
    $$
    select net.http_post(
        url := 'https://ikaros-api.onrender.com/worker/run',
        timeout_milliseconds := 60000
    );
    $$
);

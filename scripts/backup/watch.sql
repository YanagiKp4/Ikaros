-- Una fila por problema. Los textos salen en un aviso publico: sin datos personales.
select 'Los recordatorios no se revisan desde hace mas de 15 minutos.'
where not exists (
    select from net._http_response
    where status_code = 202 and created > now() - interval '15 minutes'
)
union all
select 'Hay recordatorios vencidos que no se enviaron.'
where exists (
    select from public.reminders
    where status in ('pending', 'processing')
        and remind_at < now() - interval '15 minutes'
)
union all
select 'Fallo el envio de un recordatorio en la ultima hora.'
where exists (
    select from public.reminders
    where status = 'failed' and updated_at > now() - interval '1 hour'
);

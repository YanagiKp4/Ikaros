-- Busqueda en lo guardado: notas, tareas y archivos, con el texto que se saco de ellos.
-- Funciona por palabras, sin tildes y por raiz: "facturas electronicas" encuentra
-- "Factura electrónica".
create function public.search_words(value text)
returns text
language sql immutable parallel safe set search_path = ''
as $$
    -- Primero quita las tildes. Luego separa por todo lo que no sea letra o numero, para
    -- abrir los nombres de archivo: "recibo_luz.pdf" son tres palabras.
    select regexp_replace(
        regexp_replace(normalize(lower(value), nfkd), '[\u0300-\u036f]', '', 'g'),
        '[^a-z0-9]+', ' ', 'g'
    );
$$;

-- El costo alto le dice a Postgres que use los indices en lugar de calcularlo por fila.
create function public.search_vector(title text, body text)
returns tsvector
language sql immutable parallel safe cost 10000 set search_path = ''
as $$
    select setweight(
        to_tsvector('pg_catalog.spanish', public.search_words(coalesce(title, ''))), 'A'
    ) || setweight(
        to_tsvector('pg_catalog.spanish', public.search_words(coalesce(body, ''))), 'B'
    );
$$;

create index notes_search_idx on public.notes
    using gin (public.search_vector(title, content));
create index tasks_search_idx on public.tasks
    using gin (public.search_vector(title, description));
create index files_search_idx on public.files
    using gin (public.search_vector(name, caption));
create index file_texts_search_idx on public.file_texts
    using gin (public.search_vector(summary, content))
    where status = 'ready';

-- Un texto corto va completo. De uno largo, los tres trozos que mas se parecen a lo
-- buscado, en su orden.
create function public.search_excerpt(content text, wanted tsquery)
returns text
language sql immutable parallel safe set search_path = ''
as $$
    select case when char_length(content) <= 1800 then content else (
        select string_agg(piece, ' [...] ' order by start)
        from (
            select start, substr(content, start, 600) as piece
            from generate_series(1, char_length(content), 500) as start
            order by
                ts_rank(public.search_vector('', substr(content, start, 600)), wanted)
                    desc nulls last,
                start
            limit 3
        ) as best
    ) end;
$$;

-- Encuentra lo que tenga alguna de las palabras, primero lo que mas se parece. Sin
-- palabras devuelve lo mas reciente. Necesita security definer porque con RLS Postgres no
-- usa los indices de busqueda. A cambio, comprueba aqui que cada persona solo busque en
-- lo suyo; Telegram entra con service_role y dice de quien es.
create function public.search_saved(
    owner uuid,
    words text default '',
    only_kind text default null,
    max_results integer default 8
)
returns table (
    kind text,
    id uuid,
    title text,
    content text,
    status text,
    due_date timestamptz,
    remind_at timestamptz,
    created_at timestamptz
)
language sql stable security definer set search_path = ''
as $$
    with asked as (
        -- Desde cuatro letras basta el comienzo: "cumple" encuentra "cumpleaños".
        select string_agg(
            quote_literal(word) || case when length(word) >= 4 then ':*' else '' end,
            ' | '
        )::tsquery as wanted
        from unnest(tsvector_to_array(public.search_vector('', words))) as word
    ),
    allowed as (
        select owner as user_id
        where owner = auth.uid() or current_setting('role', true) = 'service_role'
    ),
    matches as (
        select 'note' as kind, n.id, n.created_at,
            ts_rank(public.search_vector(n.title, n.content), wanted) as score
        from asked, allowed, public.notes as n
        where n.user_id = allowed.user_id
            and public.search_vector(n.title, n.content) @@ wanted
        union all
        select 'task', t.id, t.created_at,
            ts_rank(public.search_vector(t.title, t.description), wanted)
        from asked, allowed, public.tasks as t
        where t.user_id = allowed.user_id
            and public.search_vector(t.title, t.description) @@ wanted
        union all
        select 'file', f.id, f.created_at,
            ts_rank(public.search_vector(f.name, f.caption), wanted)
        from asked, allowed, public.files as f
        where f.user_id = allowed.user_id
            and public.search_vector(f.name, f.caption) @@ wanted
        union all
        select 'file', x.file_id, x.created_at,
            ts_rank(public.search_vector(x.summary, x.content), wanted)
        from asked, allowed, public.file_texts as x
        where x.user_id = allowed.user_id
            and x.status = 'ready'
            and public.search_vector(x.summary, x.content) @@ wanted
        union all
        select recent.kind, recent.id, recent.created_at, 0
        from asked, allowed, (
            select 'note' as kind, n.id, n.created_at, n.user_id from public.notes as n
            union all
            select 'task', t.id, t.created_at, t.user_id from public.tasks as t
            union all
            select 'file', f.id, f.created_at, f.user_id from public.files as f
        ) as recent
        where wanted is null and recent.user_id = allowed.user_id
    ),
    best as (
        select m.kind, m.id, sum(m.score) as score, min(m.created_at) as created_at
        from matches as m
        where only_kind is null or m.kind = only_kind
        group by m.kind, m.id
        order by score desc, created_at desc
        limit least(max_results, 20)
    )
    select
        b.kind,
        b.id,
        coalesce(n.title, t.title, f.name),
        case b.kind
            when 'note' then public.search_excerpt(n.content, wanted)
            when 'task' then t.description
            else concat_ws(
                E'\n',
                nullif(f.caption, ''),
                nullif(x.summary, ''),
                nullif(public.search_excerpt(x.content, wanted), '')
            )
        end,
        t.status,
        t.due_date,
        (
            select max(r.remind_at) from public.reminders as r
            where r.task_id = t.id and r.status <> 'cancelled'
        ),
        coalesce(n.created_at, t.created_at, f.created_at)
    from asked, best as b
    left join public.notes as n on b.kind = 'note' and n.id = b.id
    left join public.tasks as t on b.kind = 'task' and t.id = b.id
    left join public.files as f on b.kind = 'file' and f.id = b.id
    left join public.file_texts as x on x.file_id = f.id and x.status = 'ready'
    order by b.score desc, b.created_at desc;
$$;

revoke execute on function
    public.search_words(text),
    public.search_vector(text, text),
    public.search_excerpt(text, tsquery),
    public.search_saved(uuid, text, text, integer)
    from public, anon;
grant execute on function
    public.search_words(text),
    public.search_vector(text, text),
    public.search_excerpt(text, tsquery),
    public.search_saved(uuid, text, text, integer)
    to authenticated, service_role;

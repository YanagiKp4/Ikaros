#!/usr/bin/env bash
# Escribe en stdout un archivo SQL con todos los datos de Ikaros. La conexion llega
# por las variables PG*. El esquema no se incluye: vive en supabase/migrations.
#
# Los logs de GitHub son publicos, asi que ningun error debe mostrar datos: por eso
# psql usa VERBOSITY=sqlstate, que solo imprime el codigo del error.
set -euo pipefail

sql() {
    psql --no-psqlrc --quiet --set ON_ERROR_STOP=1 --set VERBOSITY=sqlstate --command "$1"
}

# Las columnas de auth van una por una para que un cambio interno de Supabase no
# impida restaurar. Los tokens temporales se guardan vacios, no nulos: Supabase Auth
# falla al iniciar sesion si los encuentra nulos.
user_columns="instance_id, id, aud, role, email, encrypted_password,
    email_confirmed_at, invited_at, last_sign_in_at, raw_app_meta_data,
    raw_user_meta_data, created_at, updated_at, phone, phone_confirmed_at,
    banned_until, is_sso_user, deleted_at, is_anonymous"
empty_columns="confirmation_token, recovery_token, email_change_token_new, email_change"
identity_columns="id, provider_id, user_id, identity_data, provider,
    last_sign_in_at, created_at, updated_at"

public_data=$(mktemp)
trap 'rm -f "$public_data"' EXIT

# public se lee antes que auth: una cuenta creada entre ambas lecturas queda sin
# perfil, pero nunca queda un perfil sin su cuenta.
pg_dump --data-only --schema=public --no-owner > "$public_data"

# replica evita que los triggers creen filas que ya vienen en el respaldo.
echo "set session_replication_role = replica;"
echo "copy auth.users (${user_columns//$'\n'/ }, $empty_columns) from stdin;"
sql "copy (select $user_columns, '', '', '', '' from auth.users order by id) to stdout"
echo '\.'
echo "copy auth.identities (${identity_columns//$'\n'/ }) from stdin;"
sql "copy (select $identity_columns from auth.identities order by id) to stdout"
echo '\.'
cat "$public_data"
echo "set session_replication_role = origin;"

#!/usr/bin/env bash
# Crea respaldo.sql.age: copia los datos, comprueba que se pueden restaurar en una base
# vacia y los cifra. Requiere la conexion en las variables PG*, Docker, Supabase CLI y
# age. Solo la clave privada de Jack puede abrir el resultado.
set -euo pipefail
cd "$(dirname "$0")/../.."

test_db=supabase_db_ikaros-local
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Los scripts corren dentro del contenedor, que trae la misma version de PostgreSQL.
on_production() {
    docker cp --quiet scripts/backup/supabase-ca.crt "$test_db:/tmp/supabase-ca.crt"
    docker exec --interactive --env PGHOST --env PGPORT --env PGUSER --env PGPASSWORD \
        --env PGDATABASE --env PGSSLMODE --env PGSSLROOTCERT=/tmp/supabase-ca.crt \
        "$test_db" bash -c "$(cat "$1")"
}
on_test_db() {
    docker exec --interactive --env PGHOST=127.0.0.1 --env PGUSER=postgres \
        --env PGPASSWORD=postgres --env PGDATABASE=postgres \
        "$test_db" bash -c "$(cat "$1")"
}
# Quita las lineas que cambian en cada copia aunque los datos sean iguales.
only_data() {
    grep --invert-match --extended-regexp '^(--|\\(un)?restrict )' "$1"
}

echo "Preparando la base de prueba"
applied=$(psql --no-psqlrc --tuples-only --no-align --command \
    "select max(version) from supabase_migrations.schema_migrations")
cp --recursive supabase "$work/"
for file in "$work"/supabase/migrations/*.sql; do
    version=$(basename "$file" | cut --delimiter=_ --fields=1)
    # Una migracion que aun no esta en la base real cambiaria la comparacion.
    if [[ "$version" > "$applied" ]]; then
        rm "$file"
    fi
done
supabase db start --workdir "$work"

echo "Copiando los datos"
on_production scripts/backup/dump.sh > "$work/respaldo.sql"
first_account=$(sed --quiet '3p' "$work/respaldo.sql")
if [[ "$first_account" == '\.' ]]; then
    echo "::error::La base no tiene ninguna cuenta. No se guarda un respaldo vacio."
    exit 1
fi

echo "Restaurando la copia en la base de prueba"
on_test_db scripts/backup/restore.sh < "$work/respaldo.sql"
on_test_db scripts/backup/dump.sh > "$work/restaurado.sql"
if ! cmp --silent <(only_data "$work/respaldo.sql") <(only_data "$work/restaurado.sql"); then
    echo "::error::Los datos restaurados no coinciden con los originales."
    exit 1
fi

age --recipients-file scripts/backup/public-key.txt \
    --output respaldo.sql.age "$work/respaldo.sql"
echo "Respaldo verificado y cifrado"

#!/usr/bin/env bash
# Uso: restore-files.sh <carpeta con los .age> <clave privada> <conexion>
# Sube los archivos del respaldo a un proyecto nuevo, despues de restaurar la base.
# Requiere SUPABASE_URL y SUPABASE_SECRET_KEY del proyecto nuevo. Se puede repetir.
set -euo pipefail

folder=$1
identity=$2
connection=$3
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
printf 'apikey: %s\nAuthorization: Bearer %s\n' \
    "$SUPABASE_SECRET_KEY" "$SUPABASE_SECRET_KEY" > "$work/headers"

psql --no-psqlrc --tuples-only --no-align --field-separator ' ' --set ON_ERROR_STOP=1 \
    --command "select id, user_id, mime_type from public.files" "$connection" > "$work/list"

restored=0
missing=0
while read -r id user_id mime_type; do
    if [[ ! -f "$folder/$id.age" ]]; then
        echo "Falta en el respaldo: $id"
        missing=$((missing + 1))
        continue
    fi
    age --decrypt --identity "$identity" --output "$work/file" "$folder/$id.age"
    curl --silent --show-error --fail --output /dev/null --header "@$work/headers" \
        --header "Content-Type: $mime_type" --header "x-upsert: true" \
        --data-binary "@$work/file" "$SUPABASE_URL/storage/v1/object/files/$user_id/$id"
    restored=$((restored + 1))
done < "$work/list"

echo "Archivos restaurados: $restored. Faltan: $missing."
[[ $missing == 0 ]]

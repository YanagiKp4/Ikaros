#!/usr/bin/env bash
# Deja en archivos/ una copia cifrada de cada archivo de Ikaros y avisa en la salida
# "upload" si hay que guardarla. Requiere la conexion en las variables PG*, gh y age.
#
# Supabase limita cuanto se descarga al mes, asi que cada archivo se descarga una sola
# vez: los demas se toman, ya cifrados, de la copia anterior. Se puede porque un archivo
# guardado no cambia nunca.
#
# Los logs de GitHub son publicos: aqui no se imprimen nombres, enlaces ni la clave.
set -euo pipefail
cd "$(dirname "$0")/../.."

api=${IKAROS_API:-https://ikaros-api.onrender.com}
# Las copias duran 90 dias. Se renueva antes, aunque no haya archivos nuevos.
renew_after_days=30
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir archivos "$work/previous"

query() {
    psql --no-psqlrc --tuples-only --no-align --field-separator ' ' \
        --set ON_ERROR_STOP=1 --set VERBOSITY=sqlstate --command "$1"
}

query "select id, size from public.files order by id" > "$work/list"
if [[ ! -s "$work/list" ]]; then
    echo "No hay archivos que copiar"
    exit 0
fi

# Solo sirve una copia hecha desde main en este repositorio: un PR ajeno tambien puede
# subir un artefacto con el mismo nombre.
gh api --method GET "repos/$GITHUB_REPOSITORY/actions/artifacts" \
    -f name=ikaros-archivos -f per_page=100 --jq '
        [.artifacts[] | select(
            (.expired | not)
            and .workflow_run.head_branch == "main"
            and .workflow_run.head_repository_id == .workflow_run.repository_id
        )] | max_by(.created_at) // empty | "\(.id) \(.created_at)"' > "$work/artifact"

upload=true
if [[ -s "$work/artifact" ]]; then
    read -r artifact created_at < "$work/artifact"
    gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$artifact/zip" > "$work/previous.zip"
    unzip -q "$work/previous.zip" -d "$work/previous"
    rm "$work/previous.zip"
    if [[ $(date --date "$created_at" +%s) -gt $(date --date "$renew_after_days days ago" +%s) ]]; then
        upload=false
    fi
fi

token=$(query "select token from private.backup_token")
echo "::add-mask::$token"
# En un archivo, para que no aparezca entre los procesos.
printf 'X-Backup-Token: %s\n' "$token" > "$work/headers"

download() {
    local id=$1 size=$2 url
    url=$(curl --silent --fail --max-time 60 --retry 3 --retry-all-errors \
        --request POST --header "@$work/headers" "$api/worker/files/$id/link" \
        | jq --raw-output .url) || return 1
    curl --silent --fail --max-time 300 --retry 3 --retry-all-errors \
        --output "$work/file" "$url" || return 1
    [[ $(stat --format %s "$work/file") == "$size" ]] || return 1
    age --recipients-file scripts/backup/public-key.txt \
        --output "archivos/$id.age" "$work/file"
}

copied=0
failed=0
while read -r id size; do
    if [[ -f "$work/previous/$id.age" ]]; then
        mv "$work/previous/$id.age" archivos/
    elif download "$id" "$size"; then
        copied=$((copied + 1))
        upload=true
    else
        rm -f "archivos/$id.age"
        failed=$((failed + 1))
    fi
done < "$work/list"

# Sin ninguna copia no hay nada que subir.
if [[ -z $(ls archivos) ]]; then
    upload=false
fi
echo "upload=$upload" >> "$GITHUB_OUTPUT"
echo "Archivos nuevos: $copied. En total: $(ls archivos | wc --lines)."

if ((failed)); then
    echo "::error::No se pudieron copiar $failed archivos."
    exit 1
fi

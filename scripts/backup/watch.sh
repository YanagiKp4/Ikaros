#!/usr/bin/env bash
# Comprueba la API, la base, los recordatorios y el respaldo, y avisa si algo falla.
set -euo pipefail
cd "$(dirname "$0")"

problems=()

# Los reintentos dan tiempo a que Render despierte o termine una publicacion.
if ! curl --silent --show-error --fail --output /dev/null --max-time 60 \
    --retry 5 --retry-delay 20 --retry-all-errors \
    https://ikaros-api.onrender.com/health; then
    problems+=("La API no responde.")
fi

if [[ "$DATABASE" != success ]]; then
    problems+=("No se pudo entrar a la base de datos.")
elif found=$(psql --no-psqlrc --tuples-only --no-align --set ON_ERROR_STOP=1 --file watch.sql); then
    if [[ -n "$found" ]]; then
        mapfile -t -O "${#problems[@]}" problems <<< "$found"
    fi
else
    problems+=("No se pudo revisar la base de datos.")
fi

recent=$(gh api --method GET \
    "repos/$GITHUB_REPOSITORY/actions/workflows/backup.yml/runs" \
    -f status=success -f per_page=1 \
    -f "created=>=$(date --utc --date '2 days ago' +%Y-%m-%dT%H:%M:%SZ)" --jq .total_count)
if [[ "$recent" == 0 ]]; then
    problems+=("No hay un respaldo correcto en los ultimos 2 dias.")
fi

if [[ "${TEST_ALERT:-}" == true ]]; then
    problems+=("Esto es una prueba del aviso. No hay que hacer nada.")
fi

if ((${#problems[@]})); then
    list=$(printf -- '- %s\n' "${problems[@]}")
    echo "$list"
    ./alert.sh "Ikaros necesita revision" failure "$list"
else
    echo "Todo funciona"
    ./alert.sh "Ikaros necesita revision" success
fi

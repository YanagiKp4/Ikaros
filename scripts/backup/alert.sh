#!/usr/bin/env bash
# Uso: alert.sh <titulo> <success|failure> [detalle]
# Un fallo abre un issue asignado al dueño del repositorio, y GitHub le envia un correo.
# Mientras siga abierto no se repite el aviso. Al recuperarse, se cierra solo.
set -euo pipefail

title=$1
result=$2
details=${3:-}
run_url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"

issue=$(TITLE=$title gh api --method GET "repos/$GITHUB_REPOSITORY/issues" \
    -f state=open -f "creator=github-actions[bot]" -f per_page=100 \
    --jq '[.[] | select(.title == env.TITLE)][0].number // empty')

if [[ "$result" == success ]]; then
    if [[ -n "$issue" ]]; then
        gh api "repos/$GITHUB_REPOSITORY/issues/$issue/comments" --silent \
            -f body="Ya funciona de nuevo. [Ver la comprobacion]($run_url)"
        gh api --method PATCH "repos/$GITHUB_REPOSITORY/issues/$issue" --silent \
            -f state=closed
    fi
elif [[ -z "$issue" ]]; then
    gh api "repos/$GITHUB_REPOSITORY/issues" --silent \
        -f title="$title" -f "assignees[]=$GITHUB_REPOSITORY_OWNER" \
        -f body="$details

[Ver el detalle]($run_url). Este aviso se cierra solo cuando todo vuelva a funcionar."
fi

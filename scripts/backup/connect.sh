#!/usr/bin/env bash
# Busca el servidor de conexion de Supabase que atiende a este proyecto y lo guarda
# en PGHOST para los pasos siguientes. Supabase reparte los proyectos entre varios.
set -euo pipefail

if [[ -z "${PGPASSWORD:-}" ]]; then
    echo "::error::Falta el secreto IKAROS_BACKUP_PASSWORD. Ver docs/respaldo.md."
    exit 1
fi

for host in aws-0-sa-east-1.pooler.supabase.com aws-1-sa-east-1.pooler.supabase.com; do
    if PGHOST=$host psql --no-psqlrc --quiet --command "select 1" > /dev/null; then
        echo "PGHOST=$host" >> "$GITHUB_ENV"
        exit 0
    fi
done

echo "::error::No se pudo conectar con la base de datos."
exit 1

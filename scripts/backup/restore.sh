#!/usr/bin/env bash
# Carga por stdin un respaldo ya descifrado en una base con las migraciones aplicadas
# y sin datos. La conexion llega como argumento o por las variables PG*. Todo o nada:
# si algo falla, la base queda como estaba.
set -euo pipefail

psql --no-psqlrc --quiet --single-transaction --output /dev/null \
    --set ON_ERROR_STOP=1 --set VERBOSITY=sqlstate --file - "$@"

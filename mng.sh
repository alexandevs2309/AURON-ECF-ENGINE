#!/usr/bin/env bash
# Carga el .env dev y ejecuta manage.py del motor.
# Uso: ./mng.sh <comando> [args...]
set -euo pipefail
cd "$(dirname "$0")"
set -a
[ -f .env ] && source .env
set +a
exec .venv/bin/python manage.py "$@"

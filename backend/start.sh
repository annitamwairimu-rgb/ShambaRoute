#!/usr/bin/env bash
set -o errexit

python manage.py migrate --noinput
if [[ "${LOAD_DEMO_DATA:-0}" == "1" ]]; then
  python manage.py seed
fi
python manage.py bootstrap_admin
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}"

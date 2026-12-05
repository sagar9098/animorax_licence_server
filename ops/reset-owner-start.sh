#!/bin/sh
set -eu
cd /app
python manage.py reset_owner_password
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8001}" --workers "${WEB_CONCURRENCY:-1}" --timeout 60 --access-logfile - --error-logfile -

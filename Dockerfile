FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN groupadd --system licensing \
    && useradd --system --gid licensing --home-dir /app licensing

COPY requirements.txt /app/requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential default-libmysqlclient-dev pkg-config \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && apt-get purge -y --auto-remove build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY . /app
# The temporary build secret is used only by static collection and is not persisted
# as runtime configuration. Production must receive its own stable private keys.
RUN DJANGO_DEBUG=true DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" \
    python manage.py collectstatic --noinput \
    && chown -R licensing:licensing /app

USER licensing
EXPOSE 8001

CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind \"0.0.0.0:${PORT:-8001}\" --workers \"${WEB_CONCURRENCY:-2}\" --timeout 60 --access-logfile - --error-logfile -"]

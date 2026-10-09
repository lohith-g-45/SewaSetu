FROM python:3.11-slim

# cron is installed for the nightly deemed-approval job (scheduler container).
RUN apt-get update && apt-get install -y --no-install-recommends cron \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Baked-in commit, surfaced at /healthz. Pass --build-arg GIT_SHA=$(git rev-parse HEAD).
ARG GIT_SHA=unknown
ENV GIT_SHA=${GIT_SHA}

RUN mkdir -p /var/sewasetu/uploads /var/log/sewasetu \
    && crontab /app/deploy/crontab \
    && chmod +x /app/deploy/entrypoint.sh

EXPOSE 8000

# Serve the ASGI app (Flask portal + both MCP servers) via a uvicorn worker.
# Threads are sized to the DB pool so the pool is never over-subscribed.
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
CMD ["gunicorn", "-k", "uvicorn.workers.UvicornWorker", \
     "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "60", \
     "--graceful-timeout", "30", "asgi:application"]

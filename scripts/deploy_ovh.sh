#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"

# Prevent two pushes from rebuilding or migrating production at the same time.
exec 9>/tmp/marketmetrics-deploy.lock
if ! flock -n 9; then
    echo "Another MarketMetrics deployment is already running." >&2
    exit 1
fi

if [[ ! -f .env.production ]]; then
    echo "Missing .env.production. Copy .env.production.example and add secrets on the VPS." >&2
    exit 1
fi

if [[ "$(stat -c '%a' .env.production)" != "600" ]]; then
    echo ".env.production must have permissions 600. Run: chmod 600 .env.production" >&2
    exit 1
fi

if grep -qE 'USER:PASSWORD|@HOST/|replace-with-a-random-secret' .env.production; then
    echo ".env.production still contains template placeholder values." >&2
    exit 1
fi

for required_variable in DATABASE_URL JWT_SECRET ALPACA_API_KEY ALPACA_SECRET_KEY; do
    if ! grep -qE "^${required_variable}=.+" .env.production; then
        echo ".env.production is missing ${required_variable}." >&2
        exit 1
    fi
done

docker compose --env-file .env.production config --quiet
docker compose --env-file .env.production build --pull app

# Keep the existing PostgreSQL service and named volume. This never creates a
# replacement database or removes marketmetrics_postgres_data.
docker compose --env-file .env.production up -d db

echo "Waiting for PostgreSQL..."
for attempt in {1..30}; do
    db_status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}starting{{end}}' marketmetrics-db-1 2>/dev/null || true)"
    if [[ "$db_status" == "healthy" ]]; then
        break
    fi
    if [[ "$db_status" == "unhealthy" ]]; then
        docker compose --env-file .env.production logs --tail=100 db
        echo "PostgreSQL failed its health check." >&2
        exit 1
    fi
    if [[ "$attempt" == "30" ]]; then
        docker compose --env-file .env.production logs --tail=100 db
        echo "Timed out waiting for PostgreSQL." >&2
        exit 1
    fi
    sleep 2
done

docker compose --env-file .env.production run --rm app alembic upgrade head
docker compose --env-file .env.production up -d --remove-orphans

echo "Waiting for the application health check..."
for attempt in {1..30}; do
    status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}starting{{end}}' marketmetrics-app-1 2>/dev/null || true)"
    if [[ "$status" == "healthy" ]]; then
        docker compose --env-file .env.production ps
        echo "MarketMetrics is healthy."
        exit 0
    fi
    if [[ "$status" == "unhealthy" ]]; then
        docker compose --env-file .env.production logs --tail=100 app
        echo "MarketMetrics failed its health check." >&2
        exit 1
    fi
    sleep 5
done

docker compose --env-file .env.production logs --tail=100 app
echo "Timed out waiting for MarketMetrics to become healthy." >&2
exit 1

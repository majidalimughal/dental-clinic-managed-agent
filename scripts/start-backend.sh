#!/usr/bin/env bash
# Start the DentalReach AI backend (FastAPI) locally. No Docker needed.
#   ./scripts/start-backend.sh            # applies migrations, then starts uvicorn with reload
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Missing $ROOT/.env. Run: cp .env.example .env  (then fill it in)" >&2
  exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
  echo "Backend virtualenv not found. Run:" >&2
  echo "  cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

# Read APP_HOST/APP_PORT from .env without exporting secrets into this shell.
read_env() { grep -E "^$1=" "$ROOT/.env" | tail -n1 | cut -d= -f2- | tr -d '"' | tr -d "'"; }
HOST="$(read_env APP_HOST)"; HOST="${HOST:-127.0.0.1}"
PORT="$(read_env APP_PORT)"; PORT="${PORT:-8000}"

echo "Applying database migrations..."
.venv/bin/alembic upgrade head

echo "Starting API on http://$HOST:$PORT  (docs: http://localhost:$PORT/docs)"
exec .venv/bin/uvicorn app.main:app --reload --host "$HOST" --port "$PORT"

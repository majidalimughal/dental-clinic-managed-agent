#!/usr/bin/env bash
# Start the DentalReach AI dashboard (Next.js) locally. No Docker needed.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/frontend"

if ! command -v pnpm >/dev/null 2>&1; then
  echo "pnpm is not installed. Install it with: npm install -g pnpm" >&2
  exit 1
fi
if [[ ! -d node_modules ]]; then
  echo "Installing frontend dependencies..."
  pnpm install
fi

echo "Starting dashboard on http://localhost:3000"
exec pnpm dev

#!/usr/bin/env bash
# Start the review backend. Reads config from backend/.env automatically.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -d .venv ]; then
  echo "Creating virtualenv and installing dependencies…"
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

if [ ! -f .env ]; then
  echo "No .env found. Configure a provider first, e.g.:"
  echo "  ./set-gemini-key.sh YOUR_GEMINI_KEY"
  echo "Continuing with Anthropic (needs ANTHROPIC_API_KEY exported)…"
fi

PORT="${PORT:-8000}"
echo "Starting backend on http://localhost:$PORT"
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port "$PORT"

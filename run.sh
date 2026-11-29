#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi
VENV_PY=".venv/bin/python"
"$VENV_PY" -m pip install -r requirements.txt
PORT="${PORT:-8000}"
echo "PC:    http://127.0.0.1:${PORT}"
echo "Phone: see /api/pair for the LAN address (same Wi-Fi)"
exec "$VENV_PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT"

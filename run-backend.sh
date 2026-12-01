#!/usr/bin/env bash
# Run the YouTube Audio Player backend.
# Usage: ./run.sh [port]   (default: 8000)
set -euo pipefail

cd "$(dirname "$0")/backend"

if [ ! -x .venv/bin/python ]; then
  echo "Creating virtualenv and installing dependencies..."
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r requirements.txt
fi

exec .venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port "${1:-8000}"

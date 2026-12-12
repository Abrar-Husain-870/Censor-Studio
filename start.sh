#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi
echo "Starting Censor Studio on http://127.0.0.1:8765 ..."
(sleep 1 && (xdg-open http://127.0.0.1:8765 || open http://127.0.0.1:8765)) &
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765


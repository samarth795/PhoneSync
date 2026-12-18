#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "Creating PhoneSync virtual environment..."
  python3 -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

if [ ! -f "frontend/dist/index.html" ] && command -v npm >/dev/null 2>&1; then
  echo "Building PhoneSync interface (first run only)..."
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi

echo
echo "PhoneSync is starting at http://127.0.0.1:8765"
echo "Plug in your iPhone, unlock it, and tap Trust if asked."
echo "Press Ctrl+C to stop."
echo
exec .venv/bin/python -m backend.app

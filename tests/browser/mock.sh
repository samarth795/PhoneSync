#!/usr/bin/env bash
# Linux smoke suite. Use a test machine with Chromium and Playwright.
set -eu
QA_DIR=$(mktemp -d)
export QA_DIR PHONESYNC_MOCK=1 PHONESYNC_MOCK_COUNT=14238 PHONESYNC_PORT=18762
export PHONESYNC_SETTINGS="$QA_DIR/settings.json" PHONESYNC_INDEX_DB="$QA_DIR/index.db"
echo "Temporary test data in $QA_DIR"
python -m backend.app >"$QA_DIR/app.log" 2>&1 &
server=$!
python -m http.server 18763 --bind 127.0.0.1 --directory site >"$QA_DIR/site.log" 2>&1 &
site=$!
trap 'kill "$site" "$server" 2>/dev/null || true' EXIT
sleep 2
kill -0 "$server" "$site"
curl -fsS 'http://127.0.0.1:18762/api/devices/mock:iphone-16-pro-max/photos?limit=20000' -o /dev/null -w 'list %{time_total}\n'
for flow in measure states site checknew parity; do
  node "tests/browser/$flow.cjs"
done
wait "$server"

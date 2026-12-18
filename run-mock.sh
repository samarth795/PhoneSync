#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PHONESYNC_MOCK=1 exec ./run.sh

#!/usr/bin/env bash
# The recording instance (D-051): same code, its own database and roster, on port 8001.
# Starts fresh every time. Between takes, press Ctrl+0 in the page to reset without a restart.
#   scripts/demo.sh              live checks (Claude, if a key is set)
#   scripts/demo.sh --offline    rules only, nothing leaves this machine
set -euo pipefail
cd "$(dirname "$0")/.."

export DEMO_MODE=true
export PP_DB_PATH="$PWD/demo.db"
export PP_ROSTER_LOCAL="$PWD/demo_roster_local.yaml"
if [[ "${1:-}" == "--offline" ]]; then
  export GATE_MODE=rules_only ANTHROPIC_API_KEY=
fi

rm -f demo.db demo.db-wal demo.db-shm demo_roster_local.yaml
echo "Demo instance: http://localhost:8001  (Ctrl+0 resets, Ctrl+1/2 fill the demo text)"
exec .venv/bin/uvicorn app.main:app --port 8001

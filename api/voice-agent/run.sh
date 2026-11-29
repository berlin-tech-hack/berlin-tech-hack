#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source .venv/bin/activate
# Same as run-mcp.sh: use the shared keys when this checkout is linked to Doppler.
if command -v doppler >/dev/null 2>&1 && doppler secrets --only-names >/dev/null 2>&1; then
  exec doppler run -- python agent.py dev
fi
exec python agent.py dev

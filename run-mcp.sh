#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/api"
# Shared API keys come from Doppler once this checkout is linked (scripts/doppler-setup.sh).
# Machine-local values stay in the env file; Doppler's values win where both define one.
if command -v doppler >/dev/null 2>&1 && doppler secrets --only-names >/dev/null 2>&1; then
  exec doppler run -- backend/.venv/bin/python backend/mcp_server.py
fi
exec backend/.venv/bin/python backend/mcp_server.py

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/api"
exec backend/.venv/bin/python backend/mcp_server.py

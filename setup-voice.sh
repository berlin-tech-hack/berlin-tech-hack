#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/api/voice-agent"
PYTHON=${PYTHON:-python3}
"$PYTHON" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
.venv/bin/python agent.py download-files

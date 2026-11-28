#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$ROOT_DIR/api"
cd "$APP_DIR"
PYTHON=${PYTHON:-python3}
command -v docker >/dev/null || { echo 'Install/start Docker Desktop first.'; exit 1; }
docker info >/dev/null 2>&1 || { echo 'Start Docker Desktop first.'; exit 1; }

# api/.env may already contain shared credentials. Fill in only the
# backend settings that are absent or empty, without replacing existing values.
(umask 077; "$PYTHON" - <<'PY'
import os
import re
import secrets
from pathlib import Path

path = Path('.env')
text = path.read_text() if path.exists() else ''
lines = text.splitlines(keepends=True)
assignment = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*?)(?:\r?\n)?$')
last_assignment = {}

for index, line in enumerate(lines):
    match = assignment.match(line)
    if match:
        last_assignment[match.group(1)] = (index, match.group(2).strip())

generated = {
    'CH_PASSWORD': lambda: secrets.token_hex(24),
    'CH_READER_PASSWORD': lambda: secrets.token_hex(24),
    'MCP_API_TOKEN': lambda: secrets.token_hex(24),
    'MCP_PORT': lambda: '8000',
}
changed = []

for key, make_value in generated.items():
    current = last_assignment.get(key)
    if current and current[1] not in ('', "''", '\"\"') and not current[1].startswith('#'):
        continue
    value = make_value()
    if current:
        lines[current[0]] = f'{key}={value}\n'
    else:
        if lines and not lines[-1].endswith(('\n', '\r')):
            lines[-1] += '\n'
        lines.append(f'{key}={value}\n')
    changed.append(key)

if changed or not path.exists():
    path.write_text(''.join(lines))
os.chmod(path, 0o600)
if changed:
    print('Generated missing settings: ' + ', '.join(changed))
PY
)
"$PYTHON" -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
docker compose up -d --wait
# Reuse already downloaded files if present. Pass --download to refresh manually.
if [ -f "${ARBIO_DATA_DIR:-data}/_meta.json" ]; then
  backend/.venv/bin/python backend/ingest.py
else
  backend/.venv/bin/python backend/ingest.py --download
fi
echo 'ClickHouse ready. Run bash run-mcp.sh in a separate terminal.'

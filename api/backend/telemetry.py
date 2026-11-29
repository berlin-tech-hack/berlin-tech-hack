"""ClickHouse observability: a mirror of case events plus one row per agent action.

Every public function swallows errors: telemetry must never break a guest call.
"""

import json
import logging
import sqlite3
import time
from datetime import datetime, timezone
from functools import wraps
from threading import Lock, Thread

log = logging.getLogger('arbio-telemetry')

TABLES = (
    # Source id is part of the key so re-mirroring the same SQLite row collapses on merge.
    '''CREATE TABLE IF NOT EXISTS case_events (
        source LowCardinality(String), source_id UInt64, case_id String, event_type String,
        step_id String, rule_id String, payload String, created_at DateTime('UTC')
    ) ENGINE=ReplacingMergeTree ORDER BY (source, source_id)''',
    '''CREATE TABLE IF NOT EXISTS agent_traces (
        ts DateTime64(3,'UTC') DEFAULT now64(3), kind LowCardinality(String), name String,
        case_id String, call_id String, ok Bool, latency_ms UInt32, detail String
    ) ENGINE=MergeTree ORDER BY (ts, kind)''',
)
# board_events has no step_id column and case_events has no rule_id; each SELECT pads the other with ''.
SOURCES = {
    'case_events': "SELECT id, case_id, event_type, COALESCE(step_id,''), '', payload, created_at FROM case_events WHERE id>? ORDER BY id",
    'board_events': "SELECT id, case_id, event_type, '', COALESCE(rule_id,''), payload, created_at FROM board_events WHERE id>? ORDER BY id",
}
MIRROR_COLUMNS = ['source', 'source_id', 'case_id', 'event_type', 'step_id', 'rule_id', 'payload', 'created_at']

_lock = Lock()
_client_cache = None
_last_id = {}


def _client():
    # Cached: a fresh HTTP session per tool call would add latency to live calls.
    global _client_cache
    if _client_cache is None:
        from config import db
        client = db(False)
        for ddl in TABLES:
            client.command(ddl)
        _client_cache = client
    return _client_cache


def _case_db():
    # config needs python-dotenv and an env file; import it only when telemetry actually runs.
    from config import CASE_DB
    return CASE_DB


def _reset():
    # Drop state after a failure so the next call reconnects and re-reads the high-water marks.
    global _client_cache
    _client_cache = None
    _last_id.clear()


def log_trace(kind, name, *, case_id='', call_id='', ok=True, latency_ms=0, detail=None):
    try:
        with _lock:
            _client().insert('agent_traces',
                [[kind, name, case_id or '', call_id or '', bool(ok), int(latency_ms), json.dumps(detail or {})]],
                column_names=['kind', 'name', 'case_id', 'call_id', 'ok', 'latency_ms', 'detail'])
    except Exception:
        log.warning('log_trace failed', exc_info=True)
        _reset()


def _timestamp(text):
    value = datetime.fromisoformat(text)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def mirror_case_events():
    try:
        with _lock:
            case_db = _case_db()
            if not case_db.exists():
                return
            client = _client()
            sqlite = sqlite3.connect(f'file:{case_db}?mode=ro', uri=True)
            try:
                for source, query in SOURCES.items():
                    if source not in _last_id:
                        _last_id[source] = client.query(
                            'SELECT max(source_id) FROM case_events WHERE source=%(s)s', parameters={'s': source}
                        ).result_rows[0][0] or 0
                    try:
                        rows = sqlite.execute(query, (_last_id[source],)).fetchall()
                    except sqlite3.OperationalError:
                        continue  # table absent: board_events until its PR lands
                    if not rows:
                        continue
                    client.insert('case_events',
                        [[source, r[0], r[1], r[2], r[3], r[4], r[5], _timestamp(r[6])] for r in rows],
                        column_names=MIRROR_COLUMNS)
                    _last_id[source] = rows[-1][0]
            finally:
                sqlite.close()
    except Exception:
        log.warning('mirror_case_events failed', exc_info=True)
        _reset()


def traced(fn):
    """Decorate an MCP tool: one agent_traces row per call, then mirror new case events."""
    @wraps(fn)
    def run(*args, **kwargs):
        started = time.monotonic()
        result = None
        try:
            result = fn(*args, **kwargs)
            return result
        finally:
            # Off the call path so a slow or down ClickHouse never delays the guest.
            Thread(target=_record, daemon=True, args=(fn.__name__, kwargs, result, started)).start()
    return run


def _record(name, kwargs, result, started):
    try:
        ctx = kwargs.get('ctx')
        call_id = ctx.request_context.request.headers.get('x-arbio-call-id', '') if ctx else ''
        # A tool that raised leaves result None; some tools return no 'ok' key and still succeeded.
        ok = isinstance(result, dict) and result.get('ok', True) is not False
        result = result if isinstance(result, dict) else {}
        # Only the outcome: arguments and returned credentials must never reach the trace.
        detail = {'tool': name, 'ok': ok, 'code': result.get('code')}
        log_trace('tool', name, case_id=str(kwargs.get('case_id', '')), call_id=call_id,
                  ok=ok, latency_ms=(time.monotonic() - started) * 1000, detail=detail)
        mirror_case_events()
    except Exception:
        log.warning('trace record failed', exc_info=True)

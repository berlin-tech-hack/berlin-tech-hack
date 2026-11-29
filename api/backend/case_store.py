"""Transactional workflow state for cases, tickets and guest-update outbox entries."""

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class CaseStoreError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class CaseStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        return connection

    def _initialize(self):
        with self._connect() as connection:
            connection.execute('PRAGMA journal_mode = WAL')
            connection.executescript('''
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY,
                    reservation_id TEXT NOT NULL,
                    unit_id TEXT NOT NULL,
                    issue_type TEXT NOT NULL,
                    playbook_id TEXT NOT NULL,
                    playbook_version INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('open', 'resolved', 'escalated')),
                    current_step INTEGER NOT NULL DEFAULT 0,
                    created_by_call_id TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    resolved_at TEXT
                );
                DROP INDEX IF EXISTS one_active_case_per_issue;
                CREATE UNIQUE INDEX one_active_case_per_issue
                    ON cases(reservation_id, issue_type)
                    WHERE status IN ('open', 'escalated') AND issue_type != 'voice_call';
                CREATE TABLE IF NOT EXISTS case_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    event_type TEXT NOT NULL,
                    step_id TEXT,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(case_id, event_type, step_id)
                );
                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL UNIQUE REFERENCES cases(id) ON DELETE CASCADE,
                    team TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('open', 'in_progress', 'resolved', 'cancelled')),
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS guest_updates (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    update_type TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('queued', 'sent', 'failed', 'cancelled')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(case_id, update_type)
                );
                CREATE TABLE IF NOT EXISTS security_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    call_id TEXT NOT NULL,
                    reservation_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS security_events_by_reservation
                    ON security_events(reservation_id, created_at);
            ''')

    @staticmethod
    def _row(row):
        return dict(row) if row else None

    def create_case(self, reservation_id, unit_id, book, call_id, channel=None):
        timestamp = now()
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT * FROM cases WHERE reservation_id=? AND issue_type=? AND status IN ('open','escalated') ORDER BY created_at DESC LIMIT 1",
                (reservation_id, book['issue_type']),
            ).fetchone()
            if existing:
                return self._row(existing), False
            case_id = 'case_' + uuid.uuid4().hex[:16]
            connection.execute(
                '''INSERT INTO cases
                   (id,reservation_id,unit_id,issue_type,playbook_id,playbook_version,status,current_step,created_by_call_id,created_at,updated_at)
                   VALUES (?,?,?,?,?,?, 'open',0,?,?,?)''',
                (case_id, reservation_id, unit_id, book['issue_type'], book['id'], book['version'], call_id, timestamp, timestamp),
            )
            connection.execute(
                'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                # Only a chat marks its channel, so every stored phone case keeps reading as a call.
                (case_id, 'case_started', None, json.dumps({
                    'call_id': call_id,
                    **({'channel': channel} if channel else {}),
                    **({'live_call': True} if book['issue_type']=='voice_call' else {}),
                    **({'live_chat': True} if book['issue_type']=='chat_thread' else {}),
                }), timestamp),
            )
            created = connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone()
            return self._row(created), True

    def get_case(self, case_id):
        with self._connect() as connection:
            return self._row(connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone())

    def bind_case(self, case_id, reservation_id, unit_id):
        """Attach an initially anonymous live call to its verified stay."""
        timestamp = now()
        with self._connect() as connection:
            connection.execute(
                'UPDATE cases SET reservation_id=?,unit_id=?,updated_at=? WHERE id=?',
                (reservation_id, unit_id, timestamp, case_id),
            )
        return self.get_case(case_id)

    def promote_call(self, case_id, reservation_id, unit_id, book):
        """Turn a live call or chat placeholder into its diagnosed support case."""
        timestamp = now()
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone()
            if not row:
                raise CaseStoreError('case_not_found', 'Support case not found.')
            if row['status'] != 'open' or row['issue_type'] not in ('voice_call', 'chat_thread'):
                raise CaseStoreError('call_not_promotable', 'The live conversation already has a workflow.')
            # A guest calling back about an issue that is still open resumes that case; promoting would break the one-active-case index.
            if connection.execute(
                "SELECT 1 FROM cases WHERE reservation_id=? AND issue_type=? AND status IN ('open','escalated')",
                (reservation_id, book['issue_type']),
            ).fetchone():
                return None
            connection.execute(
                '''UPDATE cases SET reservation_id=?,unit_id=?,issue_type=?,playbook_id=?,playbook_version=?,
                   current_step=0,updated_at=? WHERE id=?''',
                (reservation_id, unit_id, book['issue_type'], book['id'], book['version'], timestamp, case_id),
            )
            connection.execute(
                'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                (case_id, 'call_classified', None, json.dumps({'issue_type': book['issue_type']}), timestamp),
            )
        return self.get_case(case_id)

    def audit_access(self, call_id, reservation_id, action, resource_id):
        """Record that sensitive guest data was requested, never the value returned."""
        with self._connect() as connection:
            connection.execute(
                'INSERT INTO security_events(call_id,reservation_id,action,resource_id,created_at) VALUES (?,?,?,?,?)',
                (call_id, reservation_id, action, resource_id, now()),
            )

    def security_events(self, reservation_id):
        with self._connect() as connection:
            return [self._row(row) for row in connection.execute(
                'SELECT * FROM security_events WHERE reservation_id=? ORDER BY id',
                (reservation_id,),
            )]

    def resolved_between(self, start, end, limit=100):
        with self._connect() as connection:
            return [self._row(row) for row in connection.execute(
                '''SELECT * FROM cases
                   WHERE status='resolved' AND resolved_at>=? AND resolved_at<?
                   ORDER BY resolved_at DESC LIMIT ?''',
                (start, end, int(limit)),
            )]

    def active_cases(self, limit=100):
        """Cases still on somebody's desk: an open call or an escalated ticket."""
        with self._connect() as connection:
            return [self._row(row) for row in connection.execute(
                "SELECT * FROM cases WHERE status IN ('open','escalated') ORDER BY updated_at DESC LIMIT ?",
                (int(limit),),
            )]

    def record_step(self, case_id, expected_index, next_index, step_id, outcome, notes):
        timestamp = now()
        payload = {'outcome': outcome}
        if notes:
            payload['notes'] = notes
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone()
            if not row:
                raise CaseStoreError('case_not_found', 'Support case not found.')
            if row['status'] != 'open':
                raise CaseStoreError('case_not_open', 'This support case is no longer open.')
            if row['current_step'] != expected_index:
                replay = connection.execute(
                    "SELECT payload FROM case_events WHERE case_id=? AND event_type='playbook_step' AND step_id=?",
                    (case_id, step_id),
                ).fetchone()
                if replay and replay['payload'] == encoded:
                    return self._row(row), True
                raise CaseStoreError('step_out_of_order', 'Record only the current playbook step.')
            connection.execute(
                'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                (case_id, 'playbook_step', step_id, encoded, timestamp),
            )
            connection.execute(
                'UPDATE cases SET current_step=?,updated_at=? WHERE id=?',
                (next_index, timestamp, case_id),
            )
        return self.get_case(case_id), False

    def resolve_case(self, case_id, resolution):
        timestamp = now()
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone()
            if not row:
                raise CaseStoreError('case_not_found', 'Support case not found.')
            if row['status'] == 'resolved':
                return self._row(row), False
            if row['status'] != 'open':
                raise CaseStoreError('case_not_open', 'An escalated case cannot be resolved by the voice troubleshooting flow.')
            connection.execute(
                "UPDATE cases SET status='resolved',summary=?,resolved_at=?,updated_at=? WHERE id=?",
                (resolution, timestamp, timestamp, case_id),
            )
            connection.execute(
                'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                (case_id, 'case_resolved', None, json.dumps({'resolution': resolution}, ensure_ascii=False), timestamp),
            )
        return self.get_case(case_id), True

    def escalate_case(self, case_id, team, priority, title, description, summary):
        timestamp = now()
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone()
            if not row:
                raise CaseStoreError('case_not_found', 'Support case not found.')
            existing = connection.execute('SELECT * FROM tickets WHERE case_id=?', (case_id,)).fetchone()
            if existing:
                return self._row(existing), False
            if row['status'] != 'open':
                raise CaseStoreError('case_not_open', 'Only an open support case can be escalated.')
            ticket_id = 'tkt_' + uuid.uuid4().hex[:16]
            connection.execute(
                '''INSERT INTO tickets(id,case_id,team,priority,status,title,description,created_at,updated_at)
                   VALUES (?,?,?,?, 'open',?,?,?,?)''',
                (ticket_id, case_id, team, priority, title, description, timestamp, timestamp),
            )
            connection.execute(
                "UPDATE cases SET status='escalated',summary=?,updated_at=? WHERE id=?",
                (summary, timestamp, case_id),
            )
            connection.execute(
                'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                (case_id, 'ticket_created', None, json.dumps({'ticket_id': ticket_id, 'team': team, 'priority': priority}), timestamp),
            )
            ticket = connection.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone()
            return self._row(ticket), True

    def clear(self):
        """Remove every live case; their events, tickets and guest updates go with them by cascade."""
        with self._connect() as connection:
            for (case_id,) in connection.execute('SELECT id FROM cases').fetchall():
                connection.execute('DELETE FROM cases WHERE id=?', (case_id,))

    def retitle_ticket(self, case_id, title):
        with self._connect() as connection:
            connection.execute('UPDATE tickets SET title=?,updated_at=? WHERE case_id=?', (title, now(), case_id))

    def advance_ticket(self, case_id, by):
        """Move a ticket one step forward: open → in_progress → resolved. Resolving closes the case."""
        timestamp = now()
        with self._connect() as connection:
            ticket = connection.execute('SELECT * FROM tickets WHERE case_id=?', (case_id,)).fetchone()
            if not ticket:
                raise CaseStoreError('ticket_required', 'This case has no ticket.')
            status = {'open': 'in_progress', 'in_progress': 'resolved'}.get(ticket['status'])
            if status:
                connection.execute('UPDATE tickets SET status=?,updated_at=? WHERE id=?', (status, timestamp, ticket['id']))
                if status == 'resolved':
                    connection.execute("UPDATE cases SET status='resolved',resolved_at=?,updated_at=? WHERE id=?", (timestamp, timestamp, case_id))
                else:
                    connection.execute('UPDATE cases SET updated_at=? WHERE id=?', (timestamp, case_id))
                connection.execute(
                    'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                    (case_id, 'ticket_' + status, None, json.dumps({'by': by}, ensure_ascii=False), timestamp),
                )
            return self._row(connection.execute('SELECT * FROM tickets WHERE id=?', (ticket['id'],)).fetchone())

    def add_message(self, case_id, event_type, payload, touch):
        """Append a call turn or staff reply. touch=True marks the call as still going."""
        timestamp = now()
        with self._connect() as connection:
            if not connection.execute('SELECT 1 FROM cases WHERE id=?', (case_id,)).fetchone():
                raise CaseStoreError('case_not_found', 'Support case not found.')
            connection.execute(
                'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                (case_id, event_type, None, json.dumps(payload, ensure_ascii=False), timestamp),
            )
            if touch:
                connection.execute('UPDATE cases SET updated_at=? WHERE id=?', (timestamp, case_id))

    def record_event(self, case_id, event_type, step_id, payload):
        """Timeline entry; the unique key makes a repeated one a no-op."""
        with self._connect() as connection:
            connection.execute(
                'INSERT OR IGNORE INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                (case_id, event_type, step_id, json.dumps(payload, ensure_ascii=False), now()),
            )

    def queue_update(self, case_id, update_type, recipient, subject, body):
        timestamp = now()
        with self._connect() as connection:
            case = connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone()
            if not case:
                raise CaseStoreError('case_not_found', 'Support case not found.')
            if case['status'] != 'escalated':
                raise CaseStoreError('case_not_escalated', 'A ticket update can be queued only after escalation.')
            existing = connection.execute(
                'SELECT * FROM guest_updates WHERE case_id=? AND update_type=?',
                (case_id, update_type),
            ).fetchone()
            if existing:
                return self._row(existing), False
            update_id = 'upd_' + uuid.uuid4().hex[:16]
            connection.execute(
                '''INSERT INTO guest_updates(id,case_id,update_type,channel,recipient,subject,body,status,created_at,updated_at)
                   VALUES (?,?,?, 'email',?,?,?, 'queued',?,?)''',
                (update_id, case_id, update_type, recipient, subject, body, timestamp, timestamp),
            )
            connection.execute(
                'INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES (?,?,?,?,?)',
                (case_id, 'guest_update_queued', None, json.dumps({'update_id': update_id, 'update_type': update_type}), timestamp),
            )
            update = connection.execute('SELECT * FROM guest_updates WHERE id=?', (update_id,)).fetchone()
            return self._row(update), True

    def detail(self, case_id):
        with self._connect() as connection:
            case = self._row(connection.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone())
            if not case:
                return None
            events = []
            for row in connection.execute('SELECT * FROM case_events WHERE case_id=? ORDER BY id', (case_id,)):
                event = self._row(row)
                event['payload'] = json.loads(event['payload'])
                events.append(event)
            ticket = self._row(connection.execute('SELECT * FROM tickets WHERE case_id=?', (case_id,)).fetchone())
            updates = [self._row(row) for row in connection.execute(
                'SELECT * FROM guest_updates WHERE case_id=? ORDER BY created_at', (case_id,)
            )]
            return {'case': case, 'events': events, 'ticket': ticket, 'guest_updates': updates}

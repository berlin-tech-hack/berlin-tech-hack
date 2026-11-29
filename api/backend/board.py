"""Board cases: the seeded scenarios staff work on the board, with their tasks, decisions and messages.

Kept apart from the voice agent's live cases on purpose. A board case is a whole
scenario document the frontend parses as is; a live case is one playbook run.
Every change to a board case appends one row to board_events, which is the
table mirrored to ClickHouse.
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from case_store import now

KINDS = ('guest', 'auto', 'staff')
META = ('now', 'teams', 'handled', 'watching', 'upcoming')
THREAD = ('message_added', 'reply_sent')
CHANGES = ('rule_applied', 'finding_attached', 'finding_opened')
BOARD_TABLES = ('tasks', 'board_decisions', 'board_meta', 'board_events', 'board_cases')


def err(message, code):
    return {'ok': False, 'error': message, 'code': code}


def person(value):
    return ' '.join(str(value or '').split())[:80]


def scope_of(document):
    if document.get('shared'):
        return 'building'
    # A data finding (lock battery, double booking) is about the flat, and two guests means two bookings on it.
    if document.get('found') == 'data' or len(document['real']['guests']) > 1:
        return 'unit'
    return 'reservation'


def ids_resolver(repo):
    """Match a scenario's flat and guest names to the imported unit and reservations."""
    units = []

    def resolve(document):
        if not units:
            units.extend(repo.units())
        flat = document.get('flat') or ''
        # Scenario flats sometimes add the door to the listing name: "Kanalblick Work and Stay 1.2".
        named = [unit for unit in units
                 if (name := (unit.get('profile') or {}).get('name')) and (flat == name or flat.startswith(name + ' '))]
        unit = max(named, key=lambda unit: len(unit['profile']['name']), default=None)
        unit_id = unit['resourceId'] if unit else None
        names = [guest['name'] for guest in document['real']['guests'] if guest.get('name')]
        bookings = repo.reservations_for_guests(names) if names else []
        if unit_id:
            # A common name can belong to guests in other flats; never attach someone else's booking.
            bookings = [booking for booking in bookings if booking.get('unitResourceId') == unit_id]
        elif len({booking.get('unitResourceId') for booking in bookings}) == 1:
            unit_id = bookings[0].get('unitResourceId')
        else:
            bookings = []
        current = [booking for booking in bookings if booking.get('isCurrent')]
        return unit_id, [booking['resourceId'] for booking in current or bookings]

    return resolve


class BoardStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self):
        with self._connect() as connection:
            connection.execute('PRAGMA journal_mode = WAL')
            connection.executescript('''
                CREATE TABLE IF NOT EXISTS board_cases (
                    id TEXT PRIMARY KEY,
                    position INTEGER NOT NULL,
                    document TEXT NOT NULL,
                    scope TEXT NOT NULL CHECK (scope IN ('reservation', 'unit', 'building')),
                    unit_id TEXT,
                    reservation_ids TEXT NOT NULL DEFAULT '[]',
                    related_case_ids TEXT NOT NULL DEFAULT '[]',
                    found_by TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    team TEXT NOT NULL CHECK (team IN ('pm', 'gx', 'gc')),
                    text TEXT NOT NULL,
                    state TEXT NOT NULL CHECK (state IN ('open', 'done')),
                    owner TEXT,
                    rule_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS tasks_by_case ON tasks(case_id, position);
                CREATE TABLE IF NOT EXISTS board_decisions (
                    case_id TEXT PRIMARY KEY,
                    way TEXT NOT NULL CHECK (way IN ('main', 'alt')),
                    time TEXT,
                    decided_by TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS board_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS board_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_id TEXT,
                    event_type TEXT,
                    payload TEXT,
                    rule_id TEXT NULL,
                    created_at TEXT
                );
                CREATE INDEX IF NOT EXISTS board_events_by_case ON board_events(case_id, id);
            ''')

    @staticmethod
    def _event(connection, case_id, event_type, payload, timestamp, rule_id=None):
        connection.execute(
            'INSERT INTO board_events(case_id,event_type,payload,rule_id,created_at) VALUES (?,?,?,?,?)',
            (case_id, event_type, json.dumps(payload, ensure_ascii=False), rule_id, timestamp),
        )

    def has(self, case_id):
        with self._connect() as connection:
            return connection.execute('SELECT 1 FROM board_cases WHERE id=?', (case_id,)).fetchone() is not None

    def seed(self, path, resolve=None, log=None):
        """Store the scenario file once; later restarts keep what staff changed. Returns how many cases were stored."""
        with self._connect() as connection:
            if connection.execute('SELECT 1 FROM board_cases LIMIT 1').fetchone():
                return 0
        raw = json.loads(Path(path).read_text())
        timestamp = now()
        with self._connect() as connection:
            for key in META:
                connection.execute('INSERT OR REPLACE INTO board_meta(key,value) VALUES (?,?)',
                                   (key, json.dumps(raw[key], ensure_ascii=False)))
            for position, document in enumerate(raw['cases']):
                case_id = document['id']
                unit_id, reservation_ids = None, []
                if resolve:
                    try:
                        unit_id, reservation_ids = resolve(document)
                    except Exception as exc:
                        # The board must open even when ClickHouse is down; ids are an enrichment.
                        if log:
                            log.warning('Could not resolve ids for board case %s: %s', case_id, exc)
                stored = {key: value for key, value in document.items() if key != 'tasks'}
                scope = scope_of(document)
                related = document['real']['related']
                connection.execute(
                    '''INSERT INTO board_cases(id,position,document,scope,unit_id,reservation_ids,related_case_ids,found_by,created_at,updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)''',
                    (case_id, position, json.dumps(stored, ensure_ascii=False), scope, unit_id,
                     json.dumps(reservation_ids), json.dumps(related), document['found'], timestamp, timestamp),
                )
                for index, task in enumerate(document['tasks']):
                    connection.execute(
                        '''INSERT INTO tasks(id,case_id,position,team,text,state,owner,rule_id,created_at,updated_at)
                           VALUES (?,?,?,?,?,?,?,NULL,?,?)''',
                        (f'{case_id}-t{index + 1}', case_id, index, task['team'], task['text'], task['state'],
                         task.get('by'), timestamp, timestamp),
                    )
                self._event(connection, case_id, 'case_seeded',
                            {'scope': scope, 'unit_id': unit_id, 'reservation_ids': reservation_ids,
                             'tasks': len(document['tasks'])}, timestamp)
        return len(raw['cases'])

    def reservation_ids(self, case_id):
        with self._connect() as connection:
            row = connection.execute('SELECT reservation_ids FROM board_cases WHERE id=?', (case_id,)).fetchone()
            return json.loads(row['reservation_ids']) if row else []

    def _document(self, connection, row, zone):
        document = json.loads(row['document'])
        document['scope'] = row['scope']
        tasks = []
        for task in connection.execute('SELECT * FROM tasks WHERE case_id=? ORDER BY position', (row['id'],)):
            item = {'id': task['id'], 'team': task['team'], 'text': task['text'], 'state': task['state'], 'rule_id': task['rule_id']}
            # The board's parser takes a missing owner, not a null one.
            if task['owner']:
                item['by'] = task['owner']
            tasks.append(item)
        document['tasks'] = tasks
        for event in connection.execute(
            f"SELECT * FROM board_events WHERE case_id=? AND event_type IN ({','.join('?' * len(THREAD))}) ORDER BY id",
            (row['id'], *THREAD),
        ):
            payload = json.loads(event['payload'])
            # A replayed event keeps the time of the scripted day, not the wall clock it was clicked at.
            at = payload.get('t') or datetime.fromisoformat(event['created_at']).astimezone(zone).strftime('%H:%M')
            document['real']['msgs'].append({'t': at, 'who': payload['who'], 'kind': payload['kind'], 'text': payload['text']})
        document['changes'] = [
            {'at': payload['at'], 'rule_id': event['rule_id'], 'text': payload['explanation'], 'step': payload.get('step')}
            for event in connection.execute(
                f"SELECT * FROM board_events WHERE case_id=? AND event_type IN ({','.join('?' * len(CHANGES))}) ORDER BY id",
                (row['id'], *CHANGES))
            for payload in (json.loads(event['payload']),)
        ]
        return document

    def case(self, case_id, zone):
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM board_cases WHERE id=?', (case_id,)).fetchone()
            return self._document(connection, row, zone) if row else None

    def board(self, zone):
        """The board in the shape of the scenario file, plus the decisions taken on it."""
        with self._connect() as connection:
            meta = {row['key']: json.loads(row['value']) for row in connection.execute('SELECT * FROM board_meta')}
            if not meta:
                return err('The board has not been seeded.', 'board_unavailable')
            cases = [self._document(connection, row, zone)
                     for row in connection.execute('SELECT * FROM board_cases ORDER BY position')]
            decisions = {row['case_id']: {'way': row['way'], 'time': row['time']}
                         for row in connection.execute('SELECT * FROM board_decisions')}
        snapshot = {key: meta[key] for key in META}
        snapshot['cases'] = cases
        return {'ok': True, 'snapshot': snapshot, 'decisions': decisions, 'applied': meta.get('cursor', 0)}

    def meta(self, key, default=None):
        with self._connect() as connection:
            row = connection.execute('SELECT value FROM board_meta WHERE key=?', (key,)).fetchone()
            return json.loads(row['value']) if row else default

    def finding_keys(self):
        with self._connect() as connection:
            return {row[0] for row in connection.execute(
                "SELECT json_extract(payload,'$.key') FROM board_events WHERE event_type IN ('finding_attached','finding_opened')")}

    def working(self, zone):
        """Every board case as an editable dict for the rule engine: the stored document, its thread and its tasks."""
        with self._connect() as connection:
            cases = {}
            for row in connection.execute('SELECT * FROM board_cases ORDER BY position'):
                cases[row['id']] = {
                    'id': row['id'], 'position': row['position'], 'doc': json.loads(row['document']), 'scope': row['scope'],
                    'unit_id': row['unit_id'], 'reservation_ids': json.loads(row['reservation_ids']),
                    'related': json.loads(row['related_case_ids']), 'found_by': row['found_by'],
                    'msgs': self._document(connection, row, zone)['real']['msgs'],
                    'tasks': [dict(task) for task in connection.execute(
                        'SELECT id,team,text,state,owner,rule_id FROM tasks WHERE case_id=? ORDER BY position', (row['id'],))],
                }
            return cases

    def save(self, cases, events, cursor=None):
        """Write back the cases a rule or finding touched, and their events, in one transaction."""
        timestamp = now()
        with self._connect() as connection:
            for case in cases:
                if case.get('new'):
                    connection.execute(
                        '''INSERT INTO board_cases(id,position,document,scope,unit_id,reservation_ids,related_case_ids,found_by,created_at,updated_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?)''',
                        (case['id'], case['position'], json.dumps(case['doc'], ensure_ascii=False), case['scope'], case['unit_id'],
                         json.dumps(case['reservation_ids']), json.dumps(case['related']), case['found_by'], timestamp, timestamp))
                else:
                    connection.execute('UPDATE board_cases SET document=?,scope=?,related_case_ids=?,updated_at=? WHERE id=?',
                                       (json.dumps(case['doc'], ensure_ascii=False), case['scope'], json.dumps(case['related']),
                                        timestamp, case['id']))
                for position, task in enumerate(case['tasks']):
                    connection.execute(
                        '''INSERT INTO tasks(id,case_id,position,team,text,state,owner,rule_id,created_at,updated_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(id) DO UPDATE SET state=excluded.state, owner=excluded.owner, updated_at=excluded.updated_at
                           WHERE tasks.state IS NOT excluded.state OR tasks.owner IS NOT excluded.owner''',
                        (task['id'], case['id'], position, task['team'], task['text'], task['state'], task['owner'],
                         task['rule_id'], timestamp, timestamp))
            for case_id, event_type, payload, rule_id in events:
                self._event(connection, case_id, event_type, payload, timestamp, rule_id)
            if cursor is not None:
                connection.execute("INSERT OR REPLACE INTO board_meta(key,value) VALUES ('cursor',?)", (json.dumps(cursor),))

    def reset(self, path, resolve=None, log=None):
        """Put the board back to the scenario file. Live voice cases share the database and are left alone."""
        with self._connect() as connection:
            known = {row['id']: (row['unit_id'], json.loads(row['reservation_ids']))
                     for row in connection.execute('SELECT id,unit_id,reservation_ids FROM board_cases') if row['unit_id']}
            # DELETE, not a dropped table: board_events ids must keep rising for the ClickHouse mirror and the copilot cache.
            for table in BOARD_TABLES:
                connection.execute(f'DELETE FROM {table}')

        def again(document):
            # The ids were resolved once already; reuse them so a rehearsal does not wait on ClickHouse.
            return known[document['id']] if document['id'] in known else resolve(document) if resolve else (None, [])

        return self.seed(path, again, log)

    def tick_task(self, case_id, task_id, state, by):
        if state not in ('open', 'done'):
            return err('state must be open or done.', 'invalid_request')
        owner = person(by) or None
        timestamp = now()
        with self._connect() as connection:
            task = connection.execute('SELECT * FROM tasks WHERE id=? AND case_id=?', (task_id, case_id)).fetchone()
            if not task:
                return err('Task not found.', 'task_not_found')
            if (task['state'], task['owner']) != (state, owner):
                connection.execute('UPDATE tasks SET state=?,owner=?,updated_at=? WHERE id=?', (state, owner, timestamp, task_id))
                connection.execute('UPDATE board_cases SET updated_at=? WHERE id=?', (timestamp, case_id))
                self._event(connection, case_id, 'task_ticked', {'task_id': task_id, 'state': state, 'by': owner}, timestamp, task['rule_id'])
            saved = connection.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        return {'ok': True, 'task': {'id': saved['id'], 'team': saved['team'], 'text': saved['text'], 'state': saved['state'],
                                     'by': saved['owner'], 'rule_id': saved['rule_id']}}

    def decide(self, case_id, decision, by):
        """Take the case's one decision, or take it back when decision is None."""
        timestamp = now()
        with self._connect() as connection:
            row = connection.execute('SELECT document FROM board_cases WHERE id=?', (case_id,)).fetchone()
            if not row:
                return err('Board case not found.', 'case_not_found')
            step = json.loads(row['document'])['next']
            taken = connection.execute('SELECT * FROM board_decisions WHERE case_id=?', (case_id,)).fetchone()
            if decision is None:
                if taken:
                    connection.execute('DELETE FROM board_decisions WHERE case_id=?', (case_id,))
                    self._event(connection, case_id, 'decision_undone', {'by': person(by), 'was': {'way': taken['way'], 'time': taken['time']}}, timestamp)
                return {'ok': True, 'case_id': case_id, 'decision': None}
            way, time = (decision.get('way'), decision.get('time')) if isinstance(decision, dict) else (None, None)
            if step.get('needs') != 'click' or way not in ('main', 'alt') or (way == 'alt' and not step.get('alt')):
                return err('This case has no such decision.', 'invalid_request')
            if time is not None and (not isinstance(time, str) or len(time) > 20):
                return err('time must be a short text or null.', 'invalid_request')
            if taken:
                return err('A decision is already taken on this case; undo it first.', 'decision_taken')
            connection.execute('INSERT INTO board_decisions(case_id,way,time,decided_by,created_at) VALUES (?,?,?,?,?)',
                               (case_id, way, time, person(by) or 'Staff', timestamp))
            connection.execute('UPDATE board_cases SET updated_at=? WHERE id=?', (timestamp, case_id))
            self._event(connection, case_id, 'decision_taken', {'decision': {'way': way, 'time': time}, 'by': person(by)}, timestamp)
        return {'ok': True, 'case_id': case_id, 'decision': {'way': way, 'time': time}}

    def add_message(self, case_id, who, kind, text, zone, event_type='message_added'):
        timestamp = now()
        with self._connect() as connection:
            if not connection.execute('SELECT 1 FROM board_cases WHERE id=?', (case_id,)).fetchone():
                return err('Board case not found.', 'case_not_found')
            connection.execute('UPDATE board_cases SET updated_at=? WHERE id=?', (timestamp, case_id))
            self._event(connection, case_id, event_type, {'who': who, 'kind': kind, 'text': text}, timestamp)
        return {'ok': True, 'case': self.case(case_id, zone)}

    def reply(self, case_id, text, by, zone):
        return self.add_message(case_id, by, 'staff', text, zone, event_type='reply_sent')

    def events(self, case_id):
        with self._connect() as connection:
            return [dict(row) for row in connection.execute('SELECT * FROM board_events WHERE case_id=? ORDER BY id', (case_id,))]

    def ids(self):
        """Unit, bookings and scope of every board case, which the case document itself does not carry."""
        with self._connect() as connection:
            return {row['id']: {'unit_id': row['unit_id'], 'reservation_ids': json.loads(row['reservation_ids']), 'scope': row['scope']}
                    for row in connection.execute('SELECT id,unit_id,reservation_ids,scope FROM board_cases ORDER BY position')}

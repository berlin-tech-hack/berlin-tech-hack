"""Staff copilot: a scoped case dossier, one structured Gemini call, and a fallback built from the dossier alone.

The dossier is assembled from the case's own reservation, unit, building,
property and city only, then scrubbed of credentials and contact details: the
model cannot leak what it never sees. There is no vector search on purpose;
similarity ranking would pull text about other apartments into the prompt.
"""
import json
import logging
import re
import threading
import time
from datetime import datetime

import gemini
import telemetry
from case_store import now
from operations import Operations
from playbooks import GUARDRAILS, SLA_TARGETS, playbook, policy_for
from repository import REVIEWED_BACKUPS
from staff_view import LANGUAGES, TEAM_LABELS, board_case

log = logging.getLogger('arbio-copilot')

# Board scenarios carry a category, not a playbook. Categories with no playbook get the generic guardrails only.
ISSUES = {'Heating': 'heating', 'Access': 'access', 'Internet': 'wifi', 'Equipment': 'broken_item',
          'Noise': 'noise', 'Pests': 'cleaning', 'Health': 'broken_item'}
PRIORITY = {'Urgent': 'urgent', 'High': 'high', 'Medium': 'medium', 'Low': 'low', 'normal': 'medium'}
TEAMS = {'pm': 'Property Management', 'gx': 'Guest Experience', 'gc': 'Guest Communication'}
# Live tickets go to operational teams; the board groups those under its three desks.
DESK = {'maintenance': 'pm', 'local_operations': 'pm', 'cleaning': 'pm', 'guest_experience': 'gx', 'guest_communication': 'gc'}
LAYERS = ('unit', 'building', 'property', 'city')

BOOKING, UNIT, LOCKS, JOBS, REPAIRS = 'Booking', 'Unit profile', 'Lock status', 'Open jobs', 'Repair history'
CASES, POLICY, STEPS, TASKS, THREAD, CASE = 'Other open cases', 'Playbook policy', 'Steps tried', 'Open tasks', 'Message thread', 'Case'

RETRY_AFTER = 20
HIDDEN = '[withheld]'
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
PHONE = re.compile(r'(?<![\w.,:/-])(?:\+|0)\d[\d ()/-]{6,}\d')
# Codes are only ever digits written next to one of these words; dates and prices elsewhere stay readable.
SECRET_LINE = re.compile(r'code|codice|código|\bpin\b|key ?box|schlüssel|passw|kennwort|clave|wlan|wi-?fi', re.I)
NUMBER = re.compile(r'(?<![\w.,:/-])\d{4,8}[#*]?(?![\w,:/-]|\.\d)')
# Knowledge can hold an older Wi-Fi password than the unit profile, so the known-secret list alone is not enough.
PASSWORD = re.compile(r'((?:passwor[dt]|kennwort|mot de passe|contraseña)\s*[:=]?\s*\**\s*|(?:wi-?fi|wlan)\s*:[^\n/]{1,40}/\s*)[^\s*]+', re.I)

SYSTEM = '''You are the live copilot for an Arbio staff member who has just taken over a guest case.
You receive the case dossier as JSON. Use only facts in the dossier; never invent times, prices, names or promises.

suggested_reply: a ready-to-send message to the guest, {language} Address the guest by first name and answer what they last asked or reported.
- Never ask the guest to repeat or redo anything listed in steps_tried.
- Never reveal internal notes: owner remarks, costs, limits, staff or technician names, codes, other guests or other cases.
- Obey every rule in policy.guardrails. Do not promise a date, money, a move or a visit the dossier does not confirm; an open task is still undecided. If you say you will update them, say by when, in line with policy.sla_target.
- Keep it short: two to four sentences, warm and concrete.

reply_language: the English name of the language suggested_reply is written in, for example English, German or Italian.

tips: two or three short coaching bullets in English for the staff member, at most 20 words each: how urgent it is (policy.sla_target), the approval threshold or cost rule that applies, and the most relevant knowledge guide or unit fact.

looked_up_facts: three to six exact operational facts from the dossier the staff member needs right now (for example lock battery, open jobs, repair history, other open cases in the unit or building, owner limits, technician availability). label is a short name a person would write, never a field name (for example "Owner repair limit", "Nightly rate", "Open task (Guest Communication)", not limit_eur or open_task_gc). value carries its unit and reads as plain text (for example "300 EUR", "121 EUR", "47% battery"), with every number copied from the dossier. source is the label of the dossier section it came from, as listed in sources.

recommended_action: the single next move for the staff member, the owning team (pm = Property Management, gx = Guest Experience, gc = Guest Communication), and rule_id: the id of the policy.approval_rules entry that governs this move, or null if none does.'''


# Words common in one language and rare in the others the guests write in (Italian, French, Spanish).
WORDS = {
    'English': {'the', 'and', 'is', 'are', 'we', 'you', 'this', 'that', 'not', 'of', 'my', 'our', 'there', 'with', 'what', 'have', 'please', 'thank', 'was', 'when', 'can'},
    'German': {'und', 'ist', 'wir', 'ich', 'nicht', 'das', 'die', 'der', 'ein', 'eine', 'mit', 'bitte', 'danke', 'sie', 'geht', 'noch', 'haben', 'schon', 'auch', 'kann'},
}


def written_language(text):
    """English or German when a message plainly is; None when it is short or another language."""
    words = re.findall(r'[a-zäöüß]+', str(text or '').casefold())
    hits = {language: sum(word in vocabulary for word in words) for language, vocabulary in WORDS.items()}
    best = max(hits, key=hits.get)
    others = sum(hits.values()) - hits[best]
    return best if hits[best] >= 3 and hits[best] > 2 * others else None


def err(message, code):
    return {'ok': False, 'error': message, 'code': code}


def scrub(value, secrets):
    """Replace known secrets, contact details and anything code-like with a marker, in every string."""
    if isinstance(value, dict):
        return {key: scrub(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item, secrets) for item in value]
    if not isinstance(value, str):
        return value
    for secret in secrets:
        value = value.replace(secret, HIDDEN)
    value = PASSWORD.sub(lambda match: match.group(1) + HIDDEN, PHONE.sub(HIDDEN, EMAIL.sub(HIDDEN, value)))
    return '\n'.join(NUMBER.sub(HIDDEN, line) if SECRET_LINE.search(line) else line for line in value.split('\n'))


class StaffData:
    """Staff-only tables. Read with the writer client because arbio_reader is never granted them."""

    def __init__(self, client):
        self.client = client

    def _rows(self, sql, params):
        try:
            return [json.loads(row[0]) for row in self.client.query(sql, parameters=params).result_rows]
        except Exception as exc:
            # A checkout upgraded before setup.sh re-imported the newer staff tables
            # must still show the case and fallback copilot instead of returning HTTP 500.
            log.warning('Staff dossier query unavailable: %s', type(exc).__name__)
            return []

    def jobs(self, unit_id):
        return self._rows('SELECT payload FROM cleaning_and_repairs WHERE unit_id={id:String}', {'id': unit_id})

    def technicians(self, city):
        rows = self._rows("SELECT payload FROM people WHERE JSONExtractString(payload,'type')='Technician' ORDER BY id", {})
        return [row for row in rows if (row.get('attributes') or {}).get('city') == city]


def _guest(booking):
    guest = booking.get('guest') or {}
    party = guest.get('composition') or {}
    code = str(guest.get('preferredLanguage') or 'en').lower()
    return {
        'name': guest.get('fullName'), 'first_name': guest.get('firstName'),
        'language': LANGUAGES.get(code, code), 'language_code': code, 'country': guest.get('country'),
        'arrival': booking.get('arrivalDate'), 'departure': booking.get('departureDate'),
        'check_in_time': booking.get('checkInTime'), 'check_out_time': booking.get('checkOutTime'),
        'stay_state': booking.get('lifecycleState'), 'channel': booking.get('channelName'),
        'payment_state': booking.get('paymentState'), 'nightly_rate_eur': (booking.get('pricing') or {}).get('nightlyRate'),
        'party': {key: party.get(key) for key in ('adults', 'children', 'infants', 'pets')},
        'guest_notes': (booking.get('operationalData') or {}).get('guestNotes'),
    }


def _scenario_guest(guest):
    # Only when the scenario's booking could not be matched in ClickHouse.
    language = guest.get('lang') or 'English'
    code = next((key for key, name in LANGUAGES.items() if name == language), 'en')
    return {'name': guest.get('name'), 'first_name': guest.get('first'), 'language': language, 'language_code': code,
            'stay': guest.get('stay'), 'stay_state': guest.get('state'), 'channel': guest.get('channel'),
            'payment_state': guest.get('paid'), 'party': guest.get('party'), 'guest_notes': guest.get('note')}


def _job(job):
    return {'job': job.get('name'), 'department': job.get('department'), 'status': job.get('statusName') or job.get('status'),
            'scheduled': ' '.join(part for part in (job.get('scheduledDate'), job.get('scheduledTime')) if part) or 'no date',
            'finished_at': job.get('finishedAt'), 'assignees': job.get('assignees') or [], 'notes': job.get('notes')}


class Copilot:
    def __init__(self, repo, staff, board, store, zone, snapshot_at, generate=gemini.generate):
        self.repo, self.staff, self.board, self.store, self.zone = repo, staff, board, store, zone
        self.snapshot_at = datetime.fromisoformat(snapshot_at)
        self.generate = generate
        self._cache = {}
        self._lock = threading.Lock()

    # --- Dossier --------------------------------------------------------------

    def dossier(self, case_id):
        built = self._build(str(case_id or '').strip())
        return built[0] if built else None

    def _build(self, case_id):
        if self.board.has(case_id):
            return self._board_case(case_id)
        if self.store.get_case(case_id):
            return self._live_case(case_id)
        return None

    def _board_case(self, case_id):
        doc = self.board.case(case_id, self.zone)
        ids = self.board.ids()[case_id]
        tasks = doc.get('tasks') or []
        steps = [{'step': item['text'], 'result': item.get('note') or '', 'state': item.get('state')} for item in doc.get('plan') or []]
        steps += [{'step': task['text'], 'result': 'done' + (f" by {task['by']}" if task.get('by') else ''), 'state': 'done'}
                  for task in tasks if task['state'] == 'done']
        case = {'id': case_id, 'kind': 'board', 'title': doc.get('title'), 'category': doc.get('cat'),
                'issue_type': ISSUES.get(doc.get('cat')), 'urgency': doc.get('urgency'), 'summary': doc.get('summary'),
                'scope': ids['scope'], 'owning_team': TEAMS.get(doc.get('team'))}
        return self._assemble(
            case, PRIORITY.get(doc.get('urgency'), 'medium'), ids['unit_id'], ids['reservation_ids'], doc['real']['guests'], steps,
            [{'team': task['team'], 'team_name': TEAMS.get(task['team']), 'text': task['text']} for task in tasks if task['state'] == 'open'],
            [{'at': m.get('t'), 'who': m.get('who'), 'kind': m.get('kind'), 'text': m.get('text')} for m in doc['real']['msgs']],
        )

    def _live_case(self, case_id):
        detail = self.store.detail(case_id)
        stored, ticket = detail['case'], detail['ticket']
        booking = self.repo.booking(stored['reservation_id']) or {}
        unit = self.repo.unit(stored['unit_id']) or {}
        chain = self._chain(unit)
        city = next((node.get('city') for node in chain if node.get('layer') == 'city'), None)
        book = playbook(stored['issue_type'])
        view = board_case(detail, booking, (unit.get('profile') or {}).get('name') or 'Apartment', city, book, self.zone)
        case = {'id': case_id, 'kind': 'live', 'title': view['title'], 'issue_type': stored['issue_type'], 'urgency': view['urgency'],
                'summary': view['summary'], 'status': view['status'], 'scope': 'reservation', 'next_action': view['next_action'],
                'owning_team': TEAM_LABELS.get(ticket['team'], ticket['team']) if ticket else None,
                'ticket': {key: ticket[key] for key in ('team', 'priority', 'status')} if ticket else None}
        raw = ticket['priority'] if ticket else (book or {}).get('escalation', {}).get('priority', 'normal')
        priority = PRIORITY.get(raw, raw)
        steps = [{'step': step['step'], 'result': step['outcome'] + (f" ({step['notes']})" if step['notes'] else ''), 'state': 'done'}
                 for step in view['troubleshooting']]
        thread = [{'at': line['at'], 'who': line['who'], 'kind': line['kind'], 'text': line['text']} for line in view['history']]
        return self._assemble(case, priority, stored['unit_id'], [stored['reservation_id']], [], steps, [], thread)

    def _chain(self, unit):
        chain, seen, node = [], set(), unit
        while node and node.get('resourceId') and node['resourceId'] not in seen and len(chain) < 8:
            chain.append(node)
            seen.add(node['resourceId'])
            node = self.repo.parent(node['parent']) if node.get('parent') else None
        return chain

    def _assemble(self, case, priority, unit_id, reservation_ids, scenario_guests, steps, open_tasks, thread):
        unit = (self.repo.unit(unit_id) if unit_id else None) or {}
        chain = self._chain(unit)
        layer = {node['resourceId']: node.get('layer') for node in chain}
        city = next((node.get('city') for node in chain if node.get('layer') == 'city'), None)
        prop = next((node for node in chain if node.get('layer') == 'property'), {})
        profile = unit.get('profile') or {}
        # A booking on another flat can share a guest's name; it must never enter this dossier.
        bookings = [b for b in (self.repo.booking(rid) for rid in reservation_ids) if b and b.get('unitResourceId') == unit_id]
        guests = [_guest(b) for b in bookings] or [_scenario_guest(g) for g in scenario_guests]
        units = {item['resourceId']: item for item in self.repo.units()}

        secrets = {str(item['code']) for item in REVIEWED_BACKUPS.values()}
        secrets |= {str(((u.get('profile') or {}).get('wifiDetails') or {}).get('password') or '') for u in units.values()}
        for booking in bookings:
            secrets |= {str(item.get('code') or '') for item in self.repo.access_codes(booking['resourceId'])}
        secrets = sorted((s for s in secrets if len(s) >= 4), key=len, reverse=True)

        policy = policy_for(case['issue_type'], unit.get('pmsId')) if case['issue_type'] else None
        policy = policy or {'issue_type': None, 'sla': dict(SLA_TARGETS), 'approval_rules': [], 'guardrails': list(GUARDRAILS)}
        policy['priority'] = priority
        policy['sla_target'] = SLA_TARGETS.get(priority)

        devices = [{'name': d.get('name'), 'kind': d.get('deviceKind'), 'status': d.get('status'), 'battery_percent': d.get('batteryLevel'),
                    'lock_state': d.get('lockState'), 'last_seen': d.get('lastSeenAt')}
                   for d in self.repo.lock_devices(Operations._device_ids(chain))] if chain else []
        jobs = self.staff.jobs(unit_id) if unit_id else []
        open_jobs = sorted((j for j in jobs if j.get('status') not in ('finished', 'cancelled')), key=lambda j: j.get('scheduledDate') or '9999')
        repairs = sorted((j for j in jobs if j.get('status') == 'finished' and j.get('department') != 'housekeeping'),
                         key=lambda j: j.get('finishedAt') or '', reverse=True)
        booked = {b['resourceId'] for b in bookings}

        knowledge = []
        for article in self.repo.knowledge():
            links = article.get('links') or []
            if article.get('status') != 'published':
                continue
            if any(link.get('linkMode') == 'exclude' and link.get('resourceId') in layer for link in links):
                continue
            linked = [layer[link['resourceId']] for link in links if link.get('linkMode') == 'include' and link.get('resourceId') in layer]
            if not linked:
                continue
            revision = article.get('latestRevision') or {}
            knowledge.append({'title': revision.get('title'), 'linked_to': min(linked, key=LAYERS.index),
                              'body': str(revision.get('bodyMarkdown') or '')[:2000], 'source': f"Knowledge: {revision.get('title')}"})
        knowledge.sort(key=lambda item: LAYERS.index(item['linked_to']))

        preferred = guests[0]['language'] if guests else 'English'
        last_message = next((line['text'] for line in reversed(thread) if line.get('kind') == 'guest'), '')
        dossier = {
            'case': case,
            'as_of': self.snapshot_at.astimezone(self.zone).strftime('%A %d %B %Y, %H:%M'),
            # A guest can book in French and write in English; the reply follows what they write.
            'language': written_language(last_message) or preferred,
            'preferred_language': preferred,
            'last_guest_message': last_message,
            'guests': guests,
            'unit': {
                'name': profile.get('name'), 'property': (prop.get('profile') or {}).get('name'), 'city': city,
                'location_in_building': profile.get('locationInBuilding'), 'floor': profile.get('floor'),
                'max_guests': unit.get('maxOccupancy'), 'max_pets': unit.get('maxPetsAllowed'),
                'technical': profile.get('technical'),
                'equipment': [{'name': item.get('name'), 'location': item.get('location'), 'status': item.get('status'), 'note': item.get('statusNote')}
                              for item in unit.get('equipmentAndAmenities') or [] if not item.get('suppressed')],
                'guest_faqs': [faq for faq in (unit.get('operationalInfo') or {}).get('faqs') or [] if faq.get('category') == 'guest'],
            },
            'locks': {'snapshot_at': self.snapshot_at.isoformat(), 'devices': devices},
            'open_jobs': [{**_job(j), 'for_this_booking': j.get('reservationResourceId') in booked} for j in open_jobs[:3]],
            'repair_history': [_job(j) for j in repairs[:3]],
            'other_open_cases': self._siblings(case['id'], unit_id, unit.get('parent'), units),
            'knowledge': knowledge,
            'technicians': [{'name': t.get('name'), 'does': t.get('description'), 'languages': (t.get('attributes') or {}).get('languages'),
                             'availability': (t.get('attributes') or {}).get('availability'), 'source': f"Technician: {t.get('name')}"}
                            for t in (self.staff.technicians(city) if city else [])],
            'policy': policy,
            'steps_tried': steps,
            'open_tasks': open_tasks,
            'thread': thread,
        }
        present = {BOOKING: guests, UNIT: unit, LOCKS: devices, JOBS: open_jobs, REPAIRS: repairs, CASES: dossier['other_open_cases'],
                   POLICY: True, STEPS: steps, TASKS: open_tasks, THREAD: thread, CASE: True}
        dossier['sources'] = ([label for label, value in present.items() if value]
                              + [item['source'] for item in knowledge] + [item['source'] for item in dossier['technicians']])
        return scrub(dossier, secrets), secrets

    def _siblings(self, case_id, unit_id, building_id, units):
        if not unit_id:
            return []

        def relation(other):
            if other == unit_id:
                return 'same unit'
            if building_id and (units.get(other) or {}).get('parent') == building_id:
                return 'same building'
            return None

        found = []
        for other_id, ids in self.board.ids().items():
            where = relation(ids['unit_id']) if other_id != case_id else None
            if where:
                doc = self.board.case(other_id, self.zone)
                # The title alone says a neighbour has a problem; the summary and cause say whether it is this guest's problem too.
                found.append({'id': other_id, 'title': doc.get('title'), 'flat': doc.get('flat'), 'relation': where, 'urgency': doc.get('urgency'),
                              'summary': doc.get('summary'), 'known_cause': (doc.get('shared') or {}).get('cause')})
        for row in self.store.active_cases():
            where = relation(row['unit_id']) if row['id'] != case_id else None
            if where:
                book = playbook(row['issue_type'])
                found.append({'id': row['id'], 'title': book['title'] if book else row['issue_type'], 'relation': where,
                              'flat': ((units.get(row['unit_id']) or {}).get('profile') or {}).get('name'), 'status': row['status']})
        return found

    # --- Fallback -------------------------------------------------------------

    def fallback(self, dossier):
        """The copilot from the dossier alone, so the widget is never empty and survives a Gemini outage."""
        policy, case = dossier['policy'], dossier['case']
        guest = dossier['guests'][0] if dossier['guests'] else {}
        code = next((key for key, name in LANGUAGES.items() if name == dossier['language'] and key in REPLIES), 'en')
        reply = REPLIES[code].format(first=guest.get('first_name') or '', when=WHEN[code].get(policy['priority'], WHEN[code]['medium']))
        rules = policy.get('approval_rules') or []

        tips = [f"{policy['priority'].capitalize()} priority: respond {policy['sla_target']}."]
        if dossier['steps_tried']:
            tips[0] += ' Already tried: ' + '; '.join(step['step'] for step in dossier['steps_tried'][:3]) + '.'
        rule = next((r for r in rules if r.get('limit_eur')), None) or next(iter(rules), None)
        if rule:
            tips.append(rule['text'])
        if dossier['knowledge']:
            tips.append(f"Guide: {dossier['knowledge'][0]['title']}.")
        if len(tips) < 2:
            tips.append(policy['guardrails'][0] if policy.get('guardrails') else 'Never repeat steps the guest already tried.')

        facts = []
        if guest:
            stay = guest.get('stay') or f"{guest.get('arrival')} to {guest.get('departure')}"
            state, paid = (str(guest.get(key) or 'unknown').replace('_', ' ') for key in ('stay_state', 'payment_state'))
            facts.append({'label': 'Stay', 'value': f"{stay}, {state}, payment {paid}", 'source': BOOKING})
        battery = [d for d in dossier['locks']['devices'] if d.get('battery_percent') is not None]
        if battery:
            low = min(battery, key=lambda d: d['battery_percent'])
            facts.append({'label': f"{low['name']} battery", 'value': f"{low['battery_percent']}%, {low['status']}", 'source': LOCKS})
        if dossier['open_jobs']:
            job = dossier['open_jobs'][0]
            facts.append({'label': 'Next open job', 'value': f"{job['job']} ({job['scheduled']})", 'source': JOBS})
        if dossier['repair_history']:
            job = dossier['repair_history'][0]
            facts.append({'label': 'Last repair', 'value': f"{job['job']}: {job['notes'] or job['status']}", 'source': REPAIRS})
        for item in rules:
            if item.get('limit_eur'):
                facts.append({'label': 'Owner repair limit', 'value': f"{item['limit_eur']} EUR", 'source': POLICY})
            if item.get('cost_eur'):
                facts.append({'label': 'Technician weekend call-out', 'value': f"{item['cost_eur']} EUR plus hours", 'source': POLICY})
        if dossier['other_open_cases']:
            facts.append({'label': 'Other open cases', 'value': '; '.join(f"{c['flat']}: {c['title']} ({c['relation']})" for c in dossier['other_open_cases'][:3]),
                          'source': CASES})
        if guest.get('nightly_rate_eur'):
            facts.append({'label': 'Nightly rate', 'value': f"{guest['nightly_rate_eur']} EUR", 'source': BOOKING})

        if dossier['open_tasks']:
            task = dossier['open_tasks'][0]
            team, text = task['team'], task['text']
        else:
            team = DESK.get((case.get('ticket') or {}).get('team'), 'gc')
            text = case.get('next_action') or f"Reply to {guest.get('first_name') or 'the guest'} and confirm the next step"
        ids = {r['id'] for r in rules}
        rule_id = 'owner_approval_repair' if team == 'pm' and 'owner_approval_repair' in ids else \
            'compensation_authority' if team == 'gx' and 'compensation_authority' in ids else None
        return {'suggested_reply': reply, 'tips': tips[:3], 'looked_up_facts': facts[:6],
                'recommended_action': {'text': text, 'team': team, 'rule_id': rule_id}}

    # --- Gemini -----------------------------------------------------------------

    @staticmethod
    def schema(dossier):
        rule_ids = [rule['id'] for rule in dossier['policy'].get('approval_rules') or []]
        rule = {'type': 'string', 'nullable': True}
        if rule_ids:
            rule['enum'] = rule_ids
        return {
            'type': 'object',
            'properties': {
                'suggested_reply': {'type': 'string'},
                'reply_language': {'type': 'string'},
                'tips': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 2, 'maxItems': 3},
                'looked_up_facts': {'type': 'array', 'maxItems': 6, 'items': {
                    'type': 'object',
                    'properties': {'label': {'type': 'string', 'description': 'Short human-readable name, never a field name'},
                                   'value': {'type': 'string', 'description': 'Plain text with its unit, e.g. 300 EUR'},
                                   'source': {'type': 'string', 'enum': dossier['sources']}},
                    'required': ['label', 'value', 'source']}},
                'recommended_action': {'type': 'object', 'properties': {
                    'text': {'type': 'string'}, 'team': {'type': 'string', 'enum': list(TEAMS)}, 'rule_id': rule},
                    'required': ['text', 'team', 'rule_id']},
            },
            'required': ['suggested_reply', 'reply_language', 'tips', 'looked_up_facts', 'recommended_action'],
        }

    @staticmethod
    def language_rule(dossier):
        # Left to judge freely, the model follows the booking's language over an English message.
        if written_language(dossier['last_guest_message']):
            return f"Write it entirely in {dossier['language']}, the language of the guest's most recent message."
        return ("Write it entirely in the language of last_guest_message, the guest's most recent own message. "
                f"Only if that is empty or too short to tell, write in their preferred language, {dossier['preferred_language']}.")

    @staticmethod
    def checked(raw, dossier, fallback, secrets):
        """Keep only what the dossier backs; anything missing or unbacked falls back to the deterministic answer."""
        haystack = json.dumps(dossier, ensure_ascii=False)
        tips = [str(tip).strip() for tip in raw.get('tips') or [] if str(tip).strip()][:3]
        facts = []
        for fact in raw.get('looked_up_facts') or []:
            label, value, source = (str(fact.get(key) or '').strip() for key in ('label', 'value', 'source'))
            # A number the dossier never mentions was made up, however plausible it reads.
            if label and value and source in dossier['sources'] and all(n in haystack for n in re.findall(r'\d+', value)):
                # A field name that slips through still must not reach the staff member as limit_eur.
                if re.fullmatch(r'[a-z0-9_]+', label):
                    label = label.replace('_', ' ').capitalize()
                facts.append({'label': label, 'value': value, 'source': source})
        action = raw.get('recommended_action') or {}
        rule_ids = {rule['id'] for rule in dossier['policy'].get('approval_rules') or []}
        reply = str(raw.get('suggested_reply') or '').strip()
        result = {
            'language': (str(raw.get('reply_language') or '').strip() or dossier['language']) if reply else dossier['language'],
            'suggested_reply': reply or fallback['suggested_reply'],
            'tips': tips if len(tips) >= 2 else (tips + [t for t in fallback['tips'] if t not in tips])[:3],
            'looked_up_facts': facts[:6] or fallback['looked_up_facts'],
            'recommended_action': {
                'text': str(action.get('text') or '').strip() or fallback['recommended_action']['text'],
                'team': action.get('team') if action.get('team') in TEAMS else fallback['recommended_action']['team'],
                'rule_id': action.get('rule_id') if action.get('rule_id') in rule_ids else None,
            },
        }
        return scrub(result, secrets)

    def _generate(self, case_id, entry):
        dossier, name = entry['dossier'], gemini.model()
        started, detail, result = time.monotonic(), {'model': name}, None
        try:
            response = self.generate('Case dossier:\n' + json.dumps(dossier, ensure_ascii=False),
                                     system=SYSTEM.replace('{language}', self.language_rule(dossier)), schema=self.schema(dossier), model_name=name)
            detail.update(gemini.usage(response))
            body = self.checked(gemini.output_json(response), dossier, entry['fallback'], entry['secrets'])
            result = self._shape(case_id, entry, body, 'gemini', name)
        except Exception as exc:
            # Only the error class and HTTP status: the prompt and the guest's data never reach the trace.
            detail.update(error=type(exc).__name__, status=getattr(exc, 'code', None))
            log.warning('Copilot generation failed for %s: %s', case_id, type(exc).__name__)
        with self._lock:
            entry['result'], entry['pending'], entry['failed_at'] = result, False, None if result else time.monotonic()
        telemetry.log_trace('llm', 'copilot', case_id=case_id, ok=result is not None,
                            latency_ms=(time.monotonic() - started) * 1000, detail=detail)

    # --- Route ------------------------------------------------------------------

    def _latest_event(self, case_id):
        if self.board.has(case_id):
            events = self.board.events(case_id)
        else:
            detail = self.store.detail(case_id)
            if not detail:
                return None
            events = detail['events']
        return events[-1]['id'] if events else 0

    def _shape(self, case_id, entry, body, source, model):
        return {'case_id': case_id, 'language': entry['dossier']['language'], **body, 'source': source,
                'pending': entry['pending'] if source == 'fallback' else False, 'model': model,
                'generated_at': now(), 'based_on_event': entry['event']}

    def copilot(self, case_id):
        """The cached Gemini answer if it is still current, else the fallback marked pending while Gemini runs.

        Never blocks on Gemini: the call runs in a background thread, the caller polls.
        """
        case_id = str(case_id or '').strip()
        event = self._latest_event(case_id)
        if event is None:
            return err('Support case not found.', 'case_not_found')
        with self._lock:
            entry = self._cache.get(case_id)
        # Several cases polled at once can hit Gemini's rate limit (429); try again after a pause, not on every poll.
        retry = entry and entry.get('failed_at') and time.monotonic() - entry['failed_at'] > RETRY_AFTER
        if not entry or entry['event'] != event or retry:
            dossier, secrets = self._build(case_id)
            entry = {'event': event, 'dossier': dossier, 'secrets': secrets, 'fallback': self.fallback(dossier),
                     'result': None, 'pending': True, 'at': now()}
            with self._lock:
                self._cache[case_id] = entry
            threading.Thread(target=self._generate, args=(case_id, entry), daemon=True).start()
        with self._lock:
            if entry['result']:
                return {'ok': True, 'copilot': entry['result']}
            fallback = {**self._shape(case_id, entry, entry['fallback'], 'fallback', None), 'generated_at': entry['at']}
        return {'ok': True, 'copilot': fallback}


REPLIES = {
    'en': 'Hi {first}, thank you for your message and for your patience. Our team is working on this now, and I will update you {when}.',
    'de': 'Hallo {first}, vielen Dank für Ihre Nachricht und Ihre Geduld. Unser Team kümmert sich gerade darum, und ich melde mich {when} wieder bei Ihnen.',
    'it': 'Ciao {first}, grazie per il messaggio e per la pazienza. Il nostro team se ne sta occupando adesso e ti aggiorno {when}.',
    'fr': 'Bonjour {first}, merci pour votre message et votre patience. Notre équipe s’en occupe maintenant et je reviens vers vous {when}.',
    'es': 'Hola {first}, gracias por tu mensaje y tu paciencia. Nuestro equipo se está ocupando ahora y te escribo de nuevo {when}.',
}
# Guest-facing wording of the SLA targets; "at once" for staff becomes a concrete hour for the guest.
WHEN = {
    'en': {'urgent': 'within the hour', 'high': 'within two hours', 'medium': 'later today', 'low': 'within 24 hours'},
    'de': {'urgent': 'innerhalb einer Stunde', 'high': 'innerhalb von zwei Stunden', 'medium': 'im Laufe des Tages', 'low': 'innerhalb von 24 Stunden'},
    'it': {'urgent': "entro un'ora", 'high': 'entro due ore', 'medium': 'in giornata', 'low': 'entro 24 ore'},
    'fr': {'urgent': "dans l’heure", 'high': 'dans les deux heures', 'medium': 'dans la journée', 'low': 'sous 24 heures'},
    'es': {'urgent': 'en menos de una hora', 'high': 'en menos de dos horas', 'medium': 'a lo largo del día', 'low': 'en menos de 24 horas'},
}

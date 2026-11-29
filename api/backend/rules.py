"""Tickets that change themselves, and say why.

An event (a guest message, a device alert, the provider's status page) lands on a
board case. Gemini only names its type; everything that changes on the board is
decided by the rules below, which are plain data plus small functions: the same
event on the same case always gives the same change and the same sentence.

A rule is {'id', 'on': event types, 'when': predicate(case, event, board),
'then': function returning (effects, explanation)}. Effects are tuples the
applier understands, so a rule never touches the database itself.
"""
import os
import re
import time

import gemini

EVENT_TYPES = (
    'guest_followup', 'hazard_reported', 'second_unit_affected', 'isp_outage',
    'job_completed', 'guest_confirmed_fixed',
    # The scripted day has a technician's offer and two lock alerts, which none of the above describe.
    'technician_offer', 'device_alert',
)
RANK = {'Urgent': 0, 'High': 1, 'Medium': 2, 'Low': 3}
SCOPES = ('reservation', 'unit', 'building')
TEAMS = {'gc': 'Guest Communication', 'pm': 'Property Management', 'gx': 'Guest Experience'}
# Only these can share one cause across flats; two bookings or two noise cases in one building are a coincidence.
SHARED_CAUSES = ('Heating', 'Internet', 'Access', 'Water', 'Power')

# Checked in order: the first match wins. Device and provider events come first because
# they also contain words ("back", "not") that read like a guest's message. A hazard comes
# before "it is back" and "repaired": wrongly raising a case is safer than wrongly closing one.
NET = r'(internet|wi-?fi|wlan|fibre|fiber|dsl|broadband|network)'
KEYWORDS = (
    ('device_alert', r'\b(battery|keypad|not reachable|offline|sensor)\b'),
    # "Outage" alone also reads "power outage" or "Heizung Störung", which must not widen to an ISP fault.
    ('isp_outage', rf'\b(status page|provider)\b|\b{NET}\b.*\b(outage|störung)|\b(outage|störung)\b.*\b{NET}\b'),
    ('technician_offer', r'\b(surcharge|call.?out)\b|\d{1,2}:\d{2}\b.*\bor\b.*\d{1,2}:\d{2}'),
    ('hazard_reported', r'\b(bugs?|bites|mou?ld|leak\w*|gas|smoke|sparks?|burning|runny nose|sick|fever|asthma|cough|injur\w*)\b'),
    ('guest_confirmed_fixed', r"\b(it is back|it's back|works again|working again|is fixed|all good now|funktioniert wieder)\b"),
    ('job_completed', r'\b(job (is )?done|completed|finished the job|repaired|has been replaced)\b'),
    ('second_unit_affected', r'\b(also|too|as well)\b.*\b(flat|apartment|neighbou?rs?|studio|loft|unit)\b'
                             r'|\b(flat|apartment|neighbou?rs?|studio|loft|unit)\b.*\b(also|too|as well)\b'),
)
# "The noise is back" or "it's back, still cold" names the problem returning, not the fix.
NOT_FIXED = r"\b(noise|loud|party|cold|broken|down|still|again and again|started)\b|\bnot\b|n't\b"

CLASSIFY_SYSTEM = (
    'You sort one message or system event about an Arbio holiday-flat support case into exactly one type.\n'
    'guest_followup: the guest writes again about the same problem, asks for news or for something.\n'
    'hazard_reported: someone reports a danger or health risk: pests, bites, mould, a leak, gas, smoke, a sick child.\n'
    'second_unit_affected: another flat in the same building has the same problem.\n'
    'isp_outage: the internet provider or its status page reports an outage.\n'
    'job_completed: a technician, cleaner or partner reports the job is done.\n'
    'guest_confirmed_fixed: the guest says the problem is solved or it works again.\n'
    'technician_offer: a technician offers times or prices for a visit.\n'
    'device_alert: a lock, keypad or sensor reports a fault or a low battery.\n'
    'Answer with the type only.'
)


def fallback_type(text, case=None):
    lowered = text.lower()
    speaker = re.match(r'\s*(\w+)[^:]{0,39}:', text)
    from_guest = bool(case and speaker and guest_named(case, speaker[1]))
    for event_type, pattern in KEYWORDS:
        if not re.search(pattern, lowered):
            continue
        # A guest proposing "14:00 or 16:00" is answering, not a technician's offer.
        if event_type == 'technician_offer' and from_guest:
            continue
        if event_type == 'guest_confirmed_fixed' and re.search(NOT_FIXED, lowered):
            continue
        return event_type
    return 'guest_followup'


def classify(text, case, generate=gemini.generate, trace=None):
    """Name the event's type: Gemini first, the keyword list when Gemini is down or out of quota."""
    started = time.monotonic()
    doc = case['doc']
    prompt = (f"Case: {doc.get('title')} ({doc.get('cat')}) in {doc.get('flat')}. "
              f"Guests: {', '.join(g['first'] for g in doc['real']['guests']) or 'none'}.\nEvent: {text}")
    try:
        response = generate(prompt, system=CLASSIFY_SYSTEM, timeout=10,
                            model_name=os.getenv('ARBIO_CLASSIFIER_MODEL', '').strip() or None,
                            schema={'type': 'object', 'required': ['event_type'],
                                    'properties': {'event_type': {'type': 'string', 'enum': list(EVENT_TYPES)}}})
        event_type = gemini.output_json(response)['event_type']
        if event_type not in EVENT_TYPES:
            raise ValueError(event_type)
        kind, source, detail = 'llm', 'gemini', {'type': event_type, **gemini.usage(response)}
    except Exception as exc:
        event_type = fallback_type(text, case)
        kind, source, detail = 'rule', 'keywords', {'type': event_type, 'gemini_error': type(exc).__name__}
    if trace is not None:
        trace.append({'kind': kind, 'name': 'classify_event', 'case_id': case['id'],
                      'latency_ms': (time.monotonic() - started) * 1000, 'detail': detail})
    return event_type, source


# --- facts the rules read from a case -------------------------------------------------

def minutes(clock):
    match = re.fullmatch(r'(\d{1,2}):(\d{2})', clock or '')
    return int(match[1]) * 60 + int(match[2]) if match else None


def duration(total):
    if total < 120:
        return f'{total} minutes'
    hours, rest = divmod(total, 60)
    return f'{hours} h {rest} min'


def first_guest(case):
    guests = case['doc']['real']['guests']
    return guests[0]['first'] if guests else 'the guest'


def guest_named(case, who):
    """The case's guest called who: 'Anna', 'anna' or 'Anna Müller' all name Anna."""
    first = (who or '').split()[0].casefold() if (who or '').split() else ''
    return next((g for g in case['doc']['real']['guests'] if g['first'].casefold() == first), None)


def child(case):
    """'a 2-year-old' or 'a child' when the party has one, else None."""
    for guest in case['doc']['real']['guests']:
        words = f"{guest.get('party', '')} {guest.get('note', '')}"
        if re.search(r'\b(child|children|son|daughter|baby|toddler)\b', words, re.I):
            age = re.search(r'(\d+)[ -]years?[ -]old', words)
            return f'a {age[1]}-year-old' if age else 'a child'
    return None


def unanswered(case, event):
    """Today's guest messages since a person last wrote: how many, the minutes since the first, and its time."""
    waiting = []
    for message in case['msgs']:
        if message['kind'] == 'staff':
            waiting = []
        elif message['kind'] == 'guest' and minutes(message['t']) is not None:
            waiting.append(message)
    if not waiting:
        return 0, 0, None
    return len(waiting), minutes(event['t']) - minutes(waiting[0]['t']), waiting[0]['t']


def fact(case, label):
    return next((value for key, value in case['doc'].get('facts', []) if key == label), None)


def arrival(case):
    for evidence in case['doc'].get('evidence', []):
        for _, value in evidence['facts']:
            if match := re.search(r'ETA (\d{1,2}:\d{2})', value):
                return match[1]
    match = re.search(r'around (\d{1,2}:\d{2})', case['doc'].get('guestNote', ''))
    return match[1] if match else None


def said(event):
    """The event's words without the speaker: 'Kowalczyk: today 16:00' -> 'today 16:00'."""
    return re.sub(r'^[^:]{1,40}:\s*', '', event['text'])


def mentions(event, pattern):
    return re.search(pattern, event['text'], re.I) is not None


def neighbours(case, board):
    """Other open board cases in the same building, by the building the scenario names."""
    building = case['doc'].get('building')
    return [other for other in board.values() if other['id'] != case['id'] and other['doc'].get('building') == building]


def raised(urgency, by=1):
    order = list(RANK)
    return order[max(RANK[urgency] - by, 0)]


# --- the rules --------------------------------------------------------------------------

def guest_waiting(case, event, board):
    count, waited, _ = unanswered(case, event)
    return count >= 2 and waited >= 30


def guest_waiting_then(case, event, board):
    count, waited, since = unanswered(case, event)
    name, kid = first_guest(case), child(case)
    vulnerable = kid and case['doc'].get('cat') in ('Heating', 'Health')
    # Fixed targets, not "one level up", so the same message twice cannot escalate twice. High means within 2 hours.
    target = 'Urgent' if vulnerable else 'High' if waited >= 120 else 'Medium'
    effects = [('urgency', target), ('due', 'now'), ('task', 'gc', f'Answer {name} now: no answer since {since}')]
    then = 'Guest Communication to answer at once'
    # HOW_WE_WORK template 11: no plan within 60 minutes and the Property Management lead decides.
    if target == 'Urgent' and waited >= 60:
        effects.append(('task', 'pm', 'Lead on duty: decide on spending money or a move'))
        then += ' and the Property Management lead to decide on spending money or a move'
    times = 'twice' if count == 2 else f'{count} times'
    who = f' and {kid} is in the flat' if vulnerable else ''
    return effects, f'{name} has written {times} in {duration(waited)} without an answer{who}: {{urgency}}, due now, {then}.'


def child_unwell(case, event, board):
    return child(case) is not None and case['doc'].get('cat') in ('Heating', 'Health') \
        and mentions(event, r'hotel|runny nose|sick|ill\b|fever|cough')


def child_unwell_then(case, event, board):
    name, kid = first_guest(case), child(case)
    where = 'a flat without heating' if case['doc'].get('cat') == 'Heating' else 'this flat'
    asks = f' and {name} asks for a hotel' if mentions(event, 'hotel') else ''
    return ([('urgency', 'Urgent'), ('due', 'now'),
             ('task', 'gx', f"Book a hotel for {name}'s family tonight"),
             ('task', 'gc', f'Tell {name} Guest Experience is booking a hotel for tonight')],
            f"{name}'s {kid.removeprefix('a ')} is unwell in {where}{asks}: {{urgency}}, "
            'Guest Experience asked to book a hotel for tonight.')


def hazard_in_flat(case, event, board):
    return case['doc'].get('cat') in ('Pests', 'Health')


def hazard_in_flat_then(case, event, board):
    flat = case['doc']['flat']
    report = f"{event['who']} reports: {said(event).rstrip('.')}" if event['who'] else event['text'].rstrip('.')
    return ([('scope', 'unit'), ('urgency', 'Urgent'), ('due', 'now'),
             ('fact', 'Evidence', f"{report} ({event['t']})"),
             ('task', 'pm', f'Block {flat} in the calendar until it is treated')],
            f'{report}, so the flat itself is the problem and the next guest '
            'would meet it too: {scope}, {urgency}, '
            'Property Management to block it until it is treated.')


def hazard_elsewhere(case, event, board):
    # Pests and Health have their own rule, and a sick child gets the hotel rule; any other hazard must still land with a team.
    if case['doc'].get('cat') == 'Noise' and not mentions(event, r'\b(gas|smoke|fire|sparks?|burning|leak\w*|injur\w*|violen\w*|threat\w*)\b'):
        # "The police came" on a noise case is the complaint confirmed, which has its own rule, not a danger in the flat.
        return False
    return case['doc'].get('cat') not in ('Pests', 'Health') and not child_unwell(case, event, board)


def hazard_elsewhere_then(case, event, board):
    name, flat = first_guest(case), case['doc']['flat']
    report = f"{event['who']} reports: {said(event).rstrip('.')}" if event['who'] else event['text'].rstrip('.')
    return ([('urgency', 'Urgent'), ('due', 'now'),
             ('fact', 'Evidence', f"{report} ({event['t']})"),
             ('task', 'gc', f'Call {name} now: check everyone is safe, leave the flat if there is gas, smoke or fire'),
             ('task', 'pm', f'On call: check the reported danger at {flat} now')],
            f'{report}: safety comes before the repair: {{urgency}}, due now, Guest Communication to call {name}, '
            'Property Management on call to check it.')


def noise_confirmed(case, event, board):
    # An apology or "we turned it down" is the guest settling it, not confirming the complaint.
    return case['doc'].get('cat') == 'Noise' and not mentions(event, r'\b(sorry|apologi[sz]e|turned (it )?down|quiet now)\b')


def noise_confirmed_then(case, event, board):
    name, owner = first_guest(case), fact(case, 'Owner') or 'the owner'
    what = 'the police came last night' if mentions(event, 'police') else 'the noise complaint'
    return ([('due', 'before 18:00'),
             ('task', 'gc', f'Remind {name} of the house rules before tonight'),
             ('task', 'pm', f'Tell {owner} what happened before building management does')],
            f'{name} confirms {what}, and a second loud night would reach the owner again: due {{due}} so the group '
            f'hears the house rules before tonight, Property Management to brief {owner}.')


def offer_then(case, event, board):
    technician = event['who'] or 'The technician'
    owner = fact(case, 'Owner') or 'the owner'
    effects = [('due', 'now'), ('fact', 'Technician offer', said(event)),
               ('task', 'pm', f'Pick a slot with {technician}: {said(event).rstrip(".")}')]
    explanation = f'{technician} offers {said(event).rstrip(".")}'
    # HOW_WE_WORK: repairs above the agreed budget need the owner's consent in writing.
    if mentions(event, 'surcharge|EUR|€'):
        effects.append(('task', 'pm', f"Get {owner}'s written consent if the visit goes over budget"))
        explanation += f'; repairs over the agreed budget need written consent from {owner}'
    return effects, explanation + ': due now for Property Management to pick the slot before it is gone.'


def isp_outage_then(case, event, board):
    name, flat = first_guest(case), case['doc']['flat']
    others = [other for other in neighbours(case, board) if other['doc']['flat'] != flat]
    fix = re.search(r'(\d{1,2}:\d{2})', event['text'])
    effects = [('scope', 'building'), ('done', 'pm', f"{event['who'] or 'Provider'}, {event['t']}"),
               ('shared', said(event).rstrip('.').capitalize(),
                [f"{other['doc']['flat']} · {other['doc']['guest']}" for other in others]),
               ('link', [other['id'] for other in others]),
               ('task', 'gc', f'Tell {name} it is a provider outage' + (f', fix expected {fix[1]}' if fix else ''))]
    effects += [('task', 'gc', f"Warn {other['doc']['guest']} in {other['doc']['flat']} the internet may be down")
                for other in others]
    if fix:
        effects.append(('task', 'pm', f'Check at {fix[1]} that the internet is back'))
    work = ''
    # HOW_WE_WORK template 8: more urgent for guests who work from the flat.
    if re.search(r'\bwork', case['doc'].get('guestNote', ''), re.I):
        effects.append(('urgency', 'High'))
        work = f'; {name} works from the flat'
    return (effects,
            f"The provider reports an outage{' with a fix expected at ' + fix[1] if fix else ''}, so the cause is outside "
            f"the flat{work}: {{scope}} ({case['doc'].get('building')}){{linked}}, {{urgency}}, "
            'the open diagnosis closed and Guest Communication to tell the guests.')


def fixed_then(case, event, board):
    name = first_guest(case)
    # A provider outage ends for the whole building at once; any other building-wide cause may still hit the other flats.
    if case['scope'] == 'building' and not case['doc'].get('shared'):
        building = case['doc'].get('building')
        return ([('task', 'pm', f'Check the other flats in {building} before closing'),
                 ('task', 'gc', f'Thank {name} and say we are checking the rest of the building')],
                f'{name} confirms it works again, but the case covers all of {building}: {{urgency}}, '
                'Property Management to check the other flats before the case closes.')
    return ([('set_urgency', 'Low'), ('set_due', 'within 24 h'), ('done', 'pm', f"{name}, {event['t']}"),
             ('task', 'gc', f'Thank {name}, offer compensation within the limits and close the case')],
            f'{name} confirms it works again: {{urgency}}, the open Property Management checks closed, and the case is '
            'ready to close once Guest Communication has offered compensation (a case closes only when the guest is told).')


def job_done_then(case, event, board):
    name = first_guest(case)
    return ([('done', 'pm', f"{event['who'] or 'Partner'}, {event['t']}"),
             ('task', 'gc', f'Ask {name} to confirm it works before closing')],
            f'The job is reported done, but a case closes only when the guest confirms the fix: Property Management\'s '
            f'tasks ticked, Guest Communication to ask {name}.')


def lock_battery(case, event, board):
    return case['doc'].get('cat') == 'Access' and mentions(event, 'battery')


def lock_battery_then(case, event, board):
    name, eta = first_guest(case), arrival(case)
    level = re.search(r'(\d+)\s?%', event['text'])
    by = f'before {eta}' if eta else 'now'
    night = ', when only the night phone works' if eta and not 7 * 60 <= minutes(eta) < 20 * 60 else ''
    return ([('urgency', 'Urgent'), ('due', by), ('fact', 'Battery alert', f"{level[1] + '%' if level else 'critical'} at {event['t']}"),
             ('task', 'pm', f'On call: change the lock batteries {by}'),
             ('task', 'gc', f'Brief the night phone: {name} may need the key box backup')],
            f"The lock reports {level[1] + '%' if level else 'a critical battery'} and {name} checks in"
            f"{' at ' + eta if eta else ''}{night}: {{urgency}}, due {{due}}, "
            'Property Management on call to change the batteries.')


def lockout(case, event, board):
    return case['doc'].get('cat') == 'Access' and mentions(event, r'not reachable|does not open|offline|blinks red')


def lockout_then(case, event, board):
    name, flat = first_guest(case), case['doc']['flat']
    night = ' at night' if not 7 * 60 <= (minutes(event['t']) or 0) < 20 * 60 else ''
    return ([('urgency', 'Urgent'), ('due', 'now'),
             ('task', 'gc', f'Call {name} now and give the key box backup'),
             ('task', 'pm', f'On call: go to {flat} with the spare keys'),
             ('task', 'gx', f'If there is no way in, offer {name} another flat')],
            (f"{name}'s code reached the keypad at {event['t']} but the lock did not answer" if mentions(event, r'\bcode\b')
             else f"The lock stopped answering at {event['t']}") + f", so {name} is likely locked out"
            f'{night}: {{urgency}}, due now, the night phone to give the key box backup, Property Management on call with '
            'the spare keys, Guest Experience to offer another flat if needed.')


def second_unit(case, event, board):
    return case['doc'].get('cat') in SHARED_CAUSES


def second_unit_then(case, event, board):
    # Only the same kind of fault can share a cause; a noise or mould case next door is not part of it.
    others = [other for other in neighbours(case, board) if other['doc'].get('cat') == case['doc'].get('cat')]
    building = case['doc'].get('building')
    return ([('scope', 'building'), ('urgency', 'High'), ('link', [o['id'] for o in others]),
             ('task', 'pm', f'Call the building management: {building} may share one cause')],
            f'A second flat in {building} is affected, so it is the building rather than the flat: {{scope}}{{linked}}, '
            '{urgency}, Property Management to call the building management.')


def always(case, event, board):
    return True


RULES = (
    {'id': 'rule.guest_waiting_escalates', 'on': ('guest_followup',), 'when': guest_waiting, 'then': guest_waiting_then},
    {'id': 'rule.child_unwell_hotel', 'on': ('guest_followup', 'hazard_reported'), 'when': child_unwell, 'then': child_unwell_then},
    {'id': 'rule.hazard_blocks_flat', 'on': ('hazard_reported',), 'when': hazard_in_flat, 'then': hazard_in_flat_then},
    {'id': 'rule.hazard_needs_team_now', 'on': ('hazard_reported',), 'when': hazard_elsewhere, 'then': hazard_elsewhere_then},
    {'id': 'rule.noise_before_tonight', 'on': ('guest_followup', 'hazard_reported'), 'when': noise_confirmed, 'then': noise_confirmed_then},
    {'id': 'rule.technician_offer_needs_owner', 'on': ('technician_offer',), 'when': always, 'then': offer_then},
    {'id': 'rule.isp_outage_widens_to_building', 'on': ('isp_outage',), 'when': always, 'then': isp_outage_then},
    {'id': 'rule.guest_confirmed_ready_to_close', 'on': ('guest_confirmed_fixed',), 'when': always, 'then': fixed_then},
    {'id': 'rule.job_done_ask_guest', 'on': ('job_completed',), 'when': always, 'then': job_done_then},
    {'id': 'rule.lock_battery_before_arrival', 'on': ('device_alert',), 'when': lock_battery, 'then': lock_battery_then},
    {'id': 'rule.lockout_backup_now', 'on': ('device_alert',), 'when': lockout, 'then': lockout_then},
    {'id': 'rule.second_unit_widens_to_building', 'on': ('second_unit_affected',), 'when': second_unit, 'then': second_unit_then},
)


# --- applying effects -------------------------------------------------------------------

def add_task(case, team, text, rule_id):
    # A rule that fires again must not stack the same task twice.
    if any(task['team'] == team and task['text'] == text for task in case['tasks']):
        return False
    case['tasks'].append({'id': f"{case['id']}-t{len(case['tasks']) + 1}", 'team': team, 'text': text,
                          'state': 'open', 'owner': None, 'rule_id': rule_id})
    return True


def link(case, other):
    changed = False
    for one, two in ((case, other), (other, case)):
        if two['id'] not in one['related']:
            one['related'].append(two['id'])
            one['doc']['real']['related'] = list(one['related'])
            changed = True
    return changed


def apply(case, effects, rule_id, board):
    """Apply effects to the working case; return {what: [before, after]} for what really changed."""
    doc, diff = case['doc'], {}

    def changed(key, before, after):
        if before != after:
            diff[key] = [before, after] if key not in diff else [diff[key][0], after]

    for effect in effects:
        kind = effect[0]
        if kind == 'urgency' and RANK[effect[1]] < RANK[doc['urgency']]:
            changed('urgency', doc['urgency'], effect[1]); doc['urgency'] = effect[1]
        elif kind == 'set_urgency':
            changed('urgency', doc['urgency'], effect[1]); doc['urgency'] = effect[1]
        # Once a case is due now, only a confirmed fix may relax it (set_due); a later rule must not push it back.
        elif kind == 'due' and doc['due'] != 'now' or kind == 'set_due':
            changed('due', doc['due'], effect[1]); doc['due'] = effect[1]
        elif kind == 'scope' and SCOPES.index(effect[1]) > SCOPES.index(case['scope']):
            changed('scope', case['scope'], effect[1]); case['scope'] = effect[1]
        elif kind == 'link':
            added = [other for other in effect[1] if other in board and link(case, board[other])]
            if added:
                diff.setdefault('linked', []).extend(added)
                for other in added:
                    board[other]['touched'] = True
        elif kind == 'task' and add_task(case, effect[1], effect[2], rule_id):
            diff.setdefault('tasks_added', []).append({'team': effect[1], 'text': effect[2]})
        elif kind == 'done':
            for task in case['tasks']:
                if task['team'] == effect[1] and task['state'] == 'open':
                    task.update(state='done', owner=effect[2])
                    diff.setdefault('tasks_done', []).append(task['text'])
        elif kind == 'fact' and [effect[1], effect[2]] not in doc['facts']:
            doc['facts'].append([effect[1], effect[2]])
            diff.setdefault('facts_added', []).append([effect[1], effect[2]])
        elif kind == 'shared' and not doc.get('shared'):
            doc['shared'] = {'cause': effect[1], 'flats': effect[2]}
            changed('shared', None, effect[1])
    if diff:
        case['touched'] = True
    return diff


def explain(text, diff, case):
    linked = f", linked to {', '.join(diff['linked'])}" if diff.get('linked') else ''
    return (text.replace('{urgency}', urgency_words(diff, case['doc'])).replace('{scope}', scope_words(diff, case))
            .replace('{linked}', linked).replace('{due}', case['doc']['due']))


def scope_words(diff, case):
    if 'scope' not in diff:
        return f"kept {case['scope']}-wide"
    before, after = diff['scope']
    return f"scope widened from the {'booking' if before == 'reservation' else before} to the {'flat' if after == 'unit' else after}"


def urgency_words(diff, doc):
    before_after = diff.get('urgency')
    if not before_after:
        return f"kept {doc['urgency']}"
    before, after = before_after
    return f"{'raised' if RANK[after] < RANK[before] else 'lowered'} from {before} to {after}"


def event_message(case, text, who=None):
    """Who said it and how the case's thread shows it. Events are written "Anna: Any news?"."""
    split = re.fullmatch(r'([^:]{1,40}):\s+(.+)', text, re.S)
    if who is None:
        who, text = (split[1], split[2]) if split else ('', text)
    guest = guest_named(case, who)
    if guest:
        # The waiting time was measured at the snapshot; once the guest writes again it is no longer the right figure.
        guest['wait'] = ''
        case['touched'] = True
    return {'who': who, 'kind': 'guest' if guest else 'auto', 'text': text}


def run_rules(case, event, board):
    """Every rule that matches the event, applied in order. Returns the changes that really changed something."""
    changes = []
    for rule in RULES:
        if event['type'] not in rule['on'] or not rule['when'](case, event, board):
            continue
        effects, explanation = rule['then'](case, event, board)
        diff = apply(case, effects, rule['id'], board)
        if diff:
            changes.append({'case_id': case['id'], 'rule_id': rule['id'],
                            'explanation': explain(explanation, diff, case),
                            'diff': diff})
    return changes


# --- detector findings ------------------------------------------------------------------

def detector_inputs(board):
    return [{'case_id': case['id'], 'unit_id': case['unit_id']} for case in board.values()
            if case['unit_id'] and case['doc'].get('cat') in SHARED_CAUSES]


def covering_case(finding, board):
    """The open case a finding belongs to, or None when the data found something nobody reported."""
    if finding['scope'] == 'building':
        cases = [board[case_id] for case_id in finding['related_case_ids'] if case_id in board]
        return min(cases, key=lambda c: (c['scope'] != 'building', RANK[c['doc']['urgency']], c['position']), default=None)
    cases = [case for case in board.values() if case['unit_id'] and case['unit_id'] == finding['unit_id']]
    # Two cases can share a flat (S08 and S09); the one about the same bookings, then the one the data found, wins.
    return min(cases, key=lambda c: (-len(set(c['reservation_ids']) & set(finding['reservation_ids'])),
                                     c['found_by'] != 'data', c['position']), default=None)


FIRST_TASK = {
    'low_lock_battery': ('pm', 'Change the lock batteries before the guest arrives'),
    'double_booking': ('gx', 'Check both bookings are paid and find the second guest another flat'),
    'turnaround_clash': ('gc', 'Move the cleaning or agree a check-out time with the guest'),
}
CATEGORY = {'low_lock_battery': 'Access', 'double_booking': 'Booking', 'turnaround_clash': 'Timing'}


def found_case(finding, position):
    """A new board case for a finding nobody reported, in the shape the board's parser reads."""
    team, task = FIRST_TASK[finding['detector']]
    case_id = 'AI-' + re.sub(r'[^a-z0-9]', '', finding['key'].split(':', 1)[1].lower())[-6:]
    doc = {
        'id': case_id, 'title': finding['title'], 'flat': finding['unit_name'] or finding['building'],
        'building': finding['building'], 'city': finding['city'], 'guest': '', 'guestNote': '',
        'cat': CATEGORY[finding['detector']], 'urgency': finding['urgency'],
        'due': 'now' if finding['urgency'] == 'Urgent' else 'today', 'state': 'needs_you', 'found': 'data',
        'team': team, 'summary': finding['summary'],
        'next': {'label': task, 'why': finding['summary'], 'needs': 'click'},
        'facts': [], 'steps': [], 'sources': [f"ClickHouse detector {finding['detector']}"], 'draft': '',
        'evidence': [], 'real': {'unit': finding['unit_name'], 'guests': [], 'msgs': [], 'earlier': 0, 'related': []},
    }
    return {'id': case_id, 'doc': doc, 'scope': finding['scope'], 'unit_id': finding['unit_id'],
            'reservation_ids': list(finding['reservation_ids']), 'related': [], 'found_by': 'data',
            'tasks': [{'id': f'{case_id}-t1', 'team': team, 'text': task, 'state': 'open', 'owner': None,
                       'rule_id': finding['rule_id']}],
            'msgs': [], 'position': position, 'new': True}


def building_then(case, finding, board):
    others = [case_id for case_id in finding['related_case_ids'] if case_id != case['id']]
    flats = dict(finding['facts']).get('Flats', '')
    return ([('scope', 'building'), ('urgency', raised(case['doc']['urgency'])), ('link', others),
             ('task', 'pm', f'Ask the building management whether one cause hits {flats}')],
            f"Open cases in {len(flats.split(', '))} flats of the {finding['building']} ({flats}) can share one cause: "
            '{scope}{linked}, {urgency}, Property Management to ask the building management.')


def attach_findings(findings, board, seen):
    """Attach each new finding to the case that covers it, or open a case for it. Returns (changes, new keys)."""
    changes, keys = [], []
    for finding in findings:
        if finding['key'] in seen or finding['key'] in keys:
            continue
        keys.append(finding['key'])
        case = covering_case(finding, board)
        if case is None:
            if finding['detector'] not in FIRST_TASK:
                continue
            case = found_case(finding, max((c['position'] for c in board.values()), default=-1) + 1)
            board[case['id']] = case
            event_type = 'finding_opened'
        else:
            event_type = 'finding_attached'
        case['doc'].setdefault('evidence', []).append(
            {'rule_id': finding['rule_id'], 'title': finding['title'], 'facts': finding['facts']})
        case['touched'] = True
        changes.append({'case_id': case['id'], 'rule_id': finding['rule_id'], 'explanation': finding['summary'],
                        'event_type': event_type, 'key': finding['key'], 'facts': finding['facts']})
        if finding['detector'] == 'building_incident':
            effects, explanation = building_then(case, finding, board)
            diff = apply(case, effects, 'rule.building_incident_links', board)
            if diff:
                changes.append({'case_id': case['id'], 'rule_id': 'rule.building_incident_links',
                                'explanation': explain(explanation, diff, case),
                                'diff': diff, 'key': finding['key']})
    return changes, keys

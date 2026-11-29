"""Read model for the staff board.

The write model (case + append-only events + ticket) is shaped for the voice
agent. Staff need a different picture of the same facts: whose move it is, how
urgent, what was already tried and what to do next. These pure functions build
that picture; they never touch a database and never return credentials,
contact details or raw operational notes.
"""
import re
from datetime import datetime, timedelta, timezone

from playbooks import outcome_policy

URGENCY = {'urgent': 'Urgent', 'high': 'High', 'normal': 'Medium', 'low': 'Low'}
# Reviewed response targets per ticket priority, worded the way the board shows a deadline.
DUE = {'urgent': 'now', 'high': 'within 2 h', 'normal': 'today', 'low': 'within 24 h'}
TEAM_LABELS = {
    'maintenance': 'Maintenance',
    'cleaning': 'Cleaning',
    'local_operations': 'Local Operations',
    'guest_experience': 'Guest Experience',
    'guest_communication': 'Guest Communication',
}
LANGUAGES = {'en': 'English', 'de': 'German', 'it': 'Italian', 'fr': 'French', 'es': 'Spanish', 'pl': 'Polish', 'nl': 'Dutch'}
CITIES = {'Wien': 'Vienna'}
# An open case that nobody has touched for this long means the call ended without an outcome.
CALL_DROPPED_AFTER = timedelta(minutes=20)


def words(identifier):
    text = str(identifier or '').replace('_', ' ').strip()
    return text[:1].upper() + text[1:]


def issue_title(text, limit=90):
    """Turn a guest sentence into a short factual fallback title without inventing details."""
    clean = ' '.join(str(text or '').split()).strip()
    clean = re.sub(r'^(?:hello|hi|hey|hallo|good (?:morning|afternoon|evening))\b[\s,.!:-]*', '', clean, flags=re.I)
    match = re.search(
        r'\b(?:issue|problem)\s+(?:with|in)\s+(?:the\s+|my\s+|our\s+)?([^,.!?;]+)',
        clean,
        flags=re.I,
    )
    if match:
        subject = re.split(r'\b(?:and|but|because)\b', match.group(1), maxsplit=1, flags=re.I)[0].strip()
        if subject:
            clean = subject if re.search(r'\b(?:issue|problem)\b', subject, re.I) else f'{subject} issue'
    clean = clean.rstrip('.') or 'Guest request needs a reply'
    clean = clean[:1].upper() + clean[1:]
    if len(clean) > limit:
        clean = clean[:limit - 1].rstrip(' ,;:-') + '…'
    return clean


def _clock(timestamp, zone):
    return datetime.fromisoformat(timestamp).astimezone(zone).strftime('%H:%M')


def _stay(booking):
    try:
        arrival = datetime.fromisoformat(booking['arrivalDate'])
        departure = datetime.fromisoformat(booking['departureDate'])
    except (KeyError, TypeError, ValueError):
        return ''
    if arrival.month == departure.month:
        return f"{arrival.day}–{departure.day} {departure.strftime('%b')}"
    return f"{arrival.day} {arrival.strftime('%b')} – {departure.day} {departure.strftime('%b')}"


def _guest(booking):
    guest = booking.get('guest') or {}
    first = guest.get('firstName') or 'Guest'
    count = (guest.get('composition') or {}).get('numberOfGuests')
    return {
        'name': guest.get('fullName') or ' '.join(part for part in (first, guest.get('lastName')) if part),
        'first': first,
        'channel': words(booking.get('channelName') or 'direct'),
        'language': LANGUAGES.get(str(guest.get('preferredLanguage') or 'en').lower(), 'English'),
        'stay': _stay(booking),
        'stay_state': words(booking.get('lifecycleState') or 'unknown').lower(),
        'paid': words(booking.get('paymentState') or 'unknown').lower(),
        'party': f"{count} guest{'s' if count != 1 else ''}" if count else 'unknown',
    }


def channel(events):
    """'chat' for a case the guest chat started, else 'call': only chat cases mark it in their first event."""
    started = next((event for event in events if event['event_type'] == 'case_started'), None)
    return 'chat' if started and started['payload'].get('channel') == 'chat' else 'call'


def _history(events, zone):
    """Turn the append-only event log into the lines a person reads, oldest first."""
    lines, steps = [], []
    chat = channel(events) == 'chat'
    for event in events:
        at = _clock(event['created_at'], zone)
        kind, payload = event['event_type'], event['payload']
        if kind == 'case_started':
            text = ('Call connected; waiting to identify the guest and request.' if payload.get('live_call') else
                    'Guest message received; Arbio Support started working on it.' if payload.get('live_chat') else
                    "Answered the guest's message and started the playbook." if chat else
                    'Answered the call, verified the booking and started the playbook.')
            lines.append({'at': at, 'who': 'AI agent', 'kind': 'auto', 'text': text})
        elif kind == 'call_classified':
            lines.append({'at': at, 'who': 'AI agent', 'kind': 'auto', 'text': f"Identified the request as {words(payload.get('issue_type')).lower()}."})
        elif kind == 'playbook_step':
            step = {'step': words(event['step_id']), 'outcome': words(payload.get('outcome')).lower(), 'notes': payload.get('notes') or ''}
            steps.append(step)
            note = f" ({step['notes']})" if step['notes'] else ''
            lines.append({'at': at, 'who': 'AI agent', 'kind': 'auto', 'text': f"{step['step']}: {step['outcome']}{note}"})
        elif kind == 'ticket_created':
            team = TEAM_LABELS.get(payload.get('team'), words(payload.get('team')))
            lines.append({'at': at, 'who': '', 'kind': 'event', 'text': f"Ticket opened for {team}, priority {payload.get('priority')}."})
        elif kind == 'guest_update_queued':
            lines.append({'at': at, 'who': '', 'kind': 'event', 'text': 'Email confirmation queued for the guest (demo outbox, not delivered).'})
        elif kind == 'guest_sms_sent':
            lines.append({'at': at, 'who': '', 'kind': 'event', 'text': f"Text sent to guest: {payload.get('label')}"})
        elif kind == 'ticket_in_progress':
            lines.append({'at': at, 'who': payload.get('by', ''), 'kind': 'staff', 'text': 'Took the ticket.'})
        elif kind == 'ticket_resolved':
            lines.append({'at': at, 'who': payload.get('by', ''), 'kind': 'staff', 'text': 'Marked the ticket resolved.'})
        elif kind == 'case_resolved':
            lines.append({'at': at, 'who': 'AI agent', 'kind': 'auto', 'text': f"Solved {'in the chat' if chat else 'on the call'}: {payload.get('resolution')}"})
        elif kind in ('message', 'reply_sent'):
            lines.append({'at': at, 'who': payload.get('who', ''), 'kind': payload.get('kind', 'staff'), 'text': payload.get('text', '')})
    return lines, steps


def _rule(book, events, ticket):
    """Name the playbook rule that sent this case to a person."""
    last = next((event for event in reversed(events) if event['event_type'] == 'playbook_step'), None)
    if not last or not ticket:
        return None
    outcome = last['payload'].get('outcome')
    action = outcome_policy(book, last['step_id'], outcome)['action'] or 'escalate'
    return (f"{book['id']}: {last['step_id']} = {outcome} → {action}, "
            f"routed to {TEAM_LABELS.get(ticket['team'], ticket['team'])} at {ticket['priority']} priority")


def board_case(detail, booking, flat, city, book, zone, now=None):
    """Project one stored case onto what the staff board and case screen show."""
    case, events, ticket = detail['case'], detail['events'], detail['ticket']
    now = now or datetime.now(timezone.utc)
    guest = _guest(booking or {})
    history, steps = _history(events, zone)
    title = book['title'] if book else words(case['issue_type'])
    total = len(book['steps']) if book else 0
    # "Wi-Fi" keeps its capitals mid-sentence; every other playbook title reads as a common noun.
    issue = title if title.startswith('Wi-Fi') else title[:1].lower() + title[1:]
    idle = now - datetime.fromisoformat(case['updated_at'])
    chat = channel(events) == 'chat'
    resolved = case['status'] == 'resolved'
    # A chat thread that goes quiet is a guest who has not replied yet, not a dropped call.
    dropped = not chat and case['status'] == 'open' and idle > CALL_DROPPED_AFTER

    if resolved:
        priority = (ticket or {}).get('priority') or (book or {}).get('escalation', {}).get('priority', 'normal')
        team = (ticket or {}).get('team')
        owner_label = TEAM_LABELS.get(team, words(team)) if team else None
        holder, headline, action_label = 'ai', 'completed', None
        if case['issue_type'] in ('voice_call', 'voice_info'):
            title = 'Guest call'
        elif case['issue_type'].startswith('chat_') or case['issue_type'] == 'guest_chat':
            title = 'Guest chat'
        next_action = 'Completed'
        summary = case['summary'] or f"The {issue} request was completed."
        reply = None
    elif ticket:
        priority, team = ticket['priority'], ticket['team']
        team_label = TEAM_LABELS.get(team, words(team))
        holder, headline, action_label = 'person', 'not solved in the chat' if chat else 'not solved on the call', 'Take the ticket'
        next_action = f"Take the {team_label} ticket and give {guest['first']} an ETA"
        owner_label = team_label
        taken_by = next((event['payload'].get('by') for event in events if event['event_type'] == 'ticket_in_progress'), None)
        if taken_by:
            headline, action_label = 'being fixed', 'Mark resolved'
            next_action = f"{taken_by} has the ticket. Mark it resolved once {guest['first']} confirms it works"
            owner_label = f"{team_label} · {taken_by}"
        summary = case['summary'] or ticket['title']
        reply = (f"Hi {guest['first']}, thank you for your patience{'' if chat else ' on the phone'}. Our {team_label.lower()} team now has "
                 f"your {issue} request and I will confirm a time with you shortly. "
                 "You do not need to explain anything again: we have everything you already tried.")
    elif dropped:
        priority, team, holder, headline, action_label = 'high', 'guest_communication', 'person', 'call ended early', 'I will follow up'
        next_action = f"Call or message {guest['first']}: the call ended at step {case['current_step'] + 1} of {total} without a fix"
        summary = f"The call ended before the {issue} playbook finished. No ticket exists yet."
        reply = (f"Hi {guest['first']}, we were cut off while looking at your {issue} problem. "
                 "I have the steps you already tried. Is it still not working?")
    else:
        priority, team, holder, action_label = (book or {}).get('escalation', {}).get('priority', 'normal'), None, 'ai', None
        headline = 'guest in the chat' if chat else 'guest on the phone'
        if case['issue_type']=='voice_call':
            title, headline = 'Guest call', 'live now'
            next_action = 'Call in progress — booking and request details are updating automatically'
            summary = 'Arbio Support is speaking with the guest. Booking and request details will appear here as they are confirmed.'
        elif case['issue_type']=='chat_thread':
            title, headline = 'Guest chat', 'live now'
            next_action = 'Chat in progress — the conversation and next step are updating automatically'
            summary = 'Arbio Support is messaging with the guest. The conversation will appear here as it develops.'
        else:
            next_action = f"{'In the chat' if chat else 'On the call'} with {guest['first']}: step {min(case['current_step'] + 1, total)} of {total}"
            summary = f"Arbio Support is working through the {issue} playbook with the guest."
        reply = None

    generic_handoffs = {'Answer the guest question', 'Reply to the guest chat'}
    handoff_title = ticket['title'] if ticket else ''
    if ticket and case['issue_type'] in ('guest_question', 'guest_chat') and handoff_title in generic_handoffs:
        # Older stored handoffs keep their generic ticket title. Recover a useful board headline
        # from the redacted transcript so they improve immediately without a data migration.
        handoff_title = issue_title(next((line['text'] for line in reversed(history) if line['kind'] == 'guest'), handoff_title))
    precise_handoff = ticket and case['issue_type'] in ('guest_question', 'guest_chat') and handoff_title not in generic_handoffs

    return {
        'id': case['id'],
        'issue_type': case['issue_type'],
        'status': 'call_dropped' if dropped else case['status'],
        # A handed-over request is titled by what the guest wants; its board column already says a person is needed.
        'title': handoff_title if precise_handoff else f"{title}: {headline}",
        'flat': flat,
        'city': CITIES.get(city, city),
        'holder': holder,
        'urgency': URGENCY.get(priority, 'Medium'),
        'due': 'completed' if resolved else ('live chat' if chat else 'live call') if holder == 'ai' else DUE.get(priority, 'today'),
        'owner': {'team': team, 'label': owner_label if ticket else TEAM_LABELS.get(team, words(team))} if team else None,
        'summary': summary,
        'next_action': next_action,
        'action_label': action_label,
        'ticket': {key: ticket[key] for key in ('id', 'team', 'priority', 'status', 'title', 'created_at', 'updated_at')} if ticket else None,
        'guest': guest,
        'history': history,
        'troubleshooting': steps,
        'rule': _rule(book, events, ticket) if book else None,
        'playbook': {'id': book['id'], 'version': book['version'], 'title': book['title']} if book else None,
        'suggested_reply': reply,
        'created_at': case['created_at'],
        'updated_at': case['updated_at'],
    }

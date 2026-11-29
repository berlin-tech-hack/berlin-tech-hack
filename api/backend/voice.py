"""Live phone turns onto the call's case thread, redacted the way the guest chat redacts its lines.

The guest speaks before verification, so a call has no case yet; its turns wait here until
start_support_case gives the call one, then land in the order they were said.
"""
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets as token_bytes
import time

from chat import booking_secrets
from copilot import HIDDEN, scrub
from operations import ANSWERED, HANDOFF_TITLE

KINDS = {'guest': 'guest', 'assistant': 'auto'}
log = logging.getLogger('arbio-voice')

# Do not depend on the LLM remembering to open the workflow.  The phone transcript
# arrives independently from MCP tool calls, so a plainly reported supported
# problem can deterministically create the case the board and transcript need.
FAILURE = r"(?:not work(?:ing)?|(?:doesn|isn)['’]?t work(?:ing)?|won['’]?t (?:connect|enter|open|unlock)|can(?:not|'t) (?:use|connect|enter|open|unlock)|unable to (?:use|connect|enter|open|unlock)|down|offline|broken|problem|issue|missing|no\s+)"
# Each pattern needs a word that says something is wrong: "What time is the cleaning?" is a question, not a complaint.
ISSUES = (
    ('noise', re.compile(r'\b(?:noise|noisy|loud|lärm|laut)\b', re.I)),
    ('cleaning', re.compile(r'\b(?:dirty|unclean|not cleaned|mould|mold|pest|cockroach|bedbugs?|towels? missing|bedding missing|schmutzig)\b', re.I)),
    ('access', re.compile(r"\b(?:locked out|lockout|key missing|keypad|smart ?lock|door code|entry code|door|lock|key|tür|schloss|schlüssel)\b.{0,60}" + FAILURE, re.I)),
    ('heating', re.compile(r"\b(?:heating|heat|hot water|boiler|radiator|thermostat|heizung|warmwasser)\b.{0,60}" + FAILURE + r'|\b(?:no heating|no heat|no hot water|cold apartment|heizung kalt)\b', re.I)),
    ('wifi', re.compile(r"\b(?:wi-?fi|wifi|internet|wlan|router|network)\b.{0,60}" + FAILURE + r'|\b(?:no internet|kein internet|wlan geht nicht)\b', re.I)),
    ('broken_item', re.compile(r"\b(?:kettle|appliance|fridge|oven|dishwasher|washing machine|furniture|bed|shower|toilet|sink|amenity|item)\b.{0,60}" + FAILURE + r'|\b(?:broken|damaged|kaputt)\b.{0,40}\b(?:kettle|appliance|fridge|oven|dishwasher|furniture|bed|shower|toilet|sink|item)\b', re.I)),
)
HANDOFF = re.compile(
    r"\b(?:human (?:support|agent)|colleague|team (?:will|can) follow up|need to (?:refer|escalate)|"
    r"cannot safely answer|can['’]?t (?:answer|change|book|confirm)|unable to (?:answer|change|book|confirm))\b",
    re.I,
)


def reported_issue(turns):
    """Return one unambiguous supported issue from the caller's own words."""
    text = ' '.join(line for kind, line in turns if kind == 'guest')[-6000:]
    return next((issue for issue, pattern in ISSUES if pattern.search(text)), None)


def spelled(secret):
    # A voice model may spell a credential out for the listener ("K, 7, x"), which an exact match would let through.
    return re.compile(r'[\s,.\-]*'.join(map(re.escape, secret)), re.I)


class Voice:
    def __init__(self, ops, timezone_name):
        self.ops, self.zone = ops, timezone_name
        self.calls = {}

    def start(self,call_id):
        """Create the dashboard record as soon as LiveKit accepts the call."""
        self.calls.setdefault(call_id,{'turns':[],'posted':0})
        return self.ops.start_call(call_id)

    def turn(self, call_id, role, text):
        """Create the live call record, then safely attach spoken turns. Caller takes the shared lock."""
        kind, text = KINDS.get(role), ' '.join(str(text or '').split())[:4000]
        if not kind or not text:
            return {'ok': False, 'error': 'Send role guest or assistant and text.', 'code': 'invalid_request'}
        call = self.calls.setdefault(call_id, {'turns': [], 'posted': 0})
        call['turns'].append((kind, text))
        case_id = self.ops.call_cases.get(call_id)
        if not case_id:
            started=self.start(call_id)
            if not started.get('ok'): return started
            case_id=started['case']['id']
        auto_started = False
        current=self.ops.case_store.get_case(case_id) if case_id and self.ops.case_store else None
        # The dashboard sees the call immediately, while caller-provided text
        # waits for verification so booking references are scrubbed before storage.
        if not self.ops._booking(call_id):
            return {'ok':True,'case_id':case_id,'posted':0,'held':len(call['turns']),'auto_started':False}
        issue = reported_issue(call['turns'][call['posted']:])
        # An answered information request or an unrelated catch-all handoff
        # must not swallow a new supported problem later in the same call.
        can_start=(not current or current['status']=='resolved' or current['issue_type']=='voice_call' or
                   (current['status']=='escalated' and current['issue_type']!=issue))
        if issue and can_start:
            started = self.ops.start_case(call_id, issue)
            if started.get('ok'):
                case_id = started['case']['id']
                current = self.ops.case_store.get_case(case_id)
                auto_started = True
                log.info('Opened %s case from verified call transcript', issue)
        elif current and current['status']=='resolved':
            # Do not append a new topic to a completed record. Hold it until a
            # new read, problem, or handoff decides where those turns belong.
            case_id=None
        generic_handoff = False
        if current and current['issue_type']=='guest_question':
            generic_handoff = (self.ops.case_store.detail(current['id'])['ticket'] or {}).get('title') == HANDOFF_TITLE
        if (not case_id or (current and current['issue_type']=='voice_call') or generic_handoff) and kind=='auto' and HANDOFF.search(text) and self.ops._booking(call_id):
            # This is the safety net when the phone model omits handoff_guest_question, or when
            # search_knowledge already opened a generic ticket. Use the latest caller request,
            # which Operations turns into a short issue title without inventing facts.
            request=next((line for speaker,line in reversed(call['turns']) if speaker=='guest'),'')
            handed=self.ops.handoff_question(call_id,request)
            if handed.get('ok'):
                case_id=handed['case']['id']; auto_started=True
                current=self.ops.case_store.get_case(case_id)
                log.info('Opened catch-all case from verified call handoff response')
        summary=None
        if kind=='auto' and call_id in self.ops.pending_answers:
            if current and current['status'] in ('open','escalated') and current['issue_type']!='voice_call':
                self.ops.clear_answer_pending(call_id)
            else:
                answered=self.ops.record_answered_question(call_id)
                if answered.get('ok'):
                    case_id=answered['case']['id']; auto_started=True; summary=answered['summary']
                    current=self.ops.case_store.get_case(case_id)
                    log.info('Opened completed-information record from verified call')
        if not case_id:
            return {'ok': True, 'posted': 0, 'held': len(call['turns'])}
        case = self.ops.case_store.get_case(case_id)
        booking = self.ops.repo.booking(case['reservation_id']) or {}
        guest = (booking.get('guest') or {}).get('firstName') or 'Guest'
        secrets = booking_secrets(self.ops, case['reservation_id'])
        posted = 0; answered = False
        for kind, line in call['turns'][call['posted']:]:
            for secret in secrets:
                line = spelled(secret).sub(HIDDEN, line)
            result = self.ops.add_case_message(case_id, guest if kind == 'guest' else 'AI agent', kind, scrub(line, secrets), self.zone)
            if not result.get('ok'):
                return result
            answered = answered or kind == 'auto'
            call['posted'] += 1; posted += 1
        if case['issue_type']=='voice_info' and case['status']=='open' and answered:
            self.ops.case_store.resolve_case(case_id,summary or ANSWERED)
            log.info('Recorded answered guest question from call transcript')
        return {'ok': True, 'case_id': case_id, 'posted': posted, 'auto_started': auto_started}

    def end(self,call_id):
        """Close an information-only call; unresolved workflows remain on the board."""
        case_id=self.ops.call_cases.get(call_id)
        case=self.ops.case_store.get_case(case_id) if case_id and self.ops.case_store else None
        changed=False
        if case and case['status']=='open' and case['issue_type'] in ('voice_call','voice_info'):
            _,changed=self.ops.case_store.resolve_case(case_id,'Guest call completed.')
        self.ops.clear_answer_pending(call_id)
        self.calls.pop(call_id,None)
        return {'ok':True,'case_id':case_id,'resolved':changed}


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def livekit_token(api_key, api_secret, claims):
    """An HS256 JWT in the shape livekit-api's AccessToken writes; the backend venv does not carry that package."""
    head = _b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    body = _b64(json.dumps(claims, separators=(',', ':')).encode())
    signature = hmac.new(api_secret.encode(), f'{head}.{body}'.encode(), hashlib.sha256).digest()
    return f'{head}.{body}.{_b64(signature)}'


def browser_call(ops, reservation_id, url, api_key, api_secret, agent_name, ttl=600):
    """Start a call from the guest's platform thread: bind a fresh call id here, then let the token dispatch the agent.

    The token reaches the browser, so it carries only the first name the agent greets with, never the reservation.
    """
    call_id = token_bytes.token_hex(16)
    bound = ops.bind_call(call_id, reservation_id)
    if not bound['ok']:
        return bound
    now = int(time.time())
    metadata = json.dumps({'call_id': call_id, 'pre_verified': True, 'guest_first_name': bound['first_name'] or ''})
    claims = {
        'iss': api_key, 'sub': f'guest-{call_id[:8]}', 'nbf': now, 'exp': now + ttl,
        'video': {'room': f'arbio-call-{call_id}', 'roomJoin': True, 'canPublish': True, 'canSubscribe': True, 'canPublishData': True},
        'roomConfig': {'agents': [{'agentName': agent_name, 'metadata': metadata}]},
    }
    return {'ok': True, 'url': url, 'token': livekit_token(api_key, api_secret, claims), 'call_id': call_id}

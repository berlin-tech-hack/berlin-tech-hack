"""Live phone turns onto the call's case thread, redacted the way the guest chat redacts its lines.

The guest speaks before verification, so a call has no case yet; its turns wait here until
start_support_case gives the call one, then land in the order they were said.
"""
import re

from chat import booking_secrets
from copilot import HIDDEN, scrub

KINDS = {'guest': 'guest', 'assistant': 'auto'}


def spelled(secret):
    # A voice model may spell a credential out for the listener ("K, 7, x"), which an exact match would let through.
    return re.compile(r'[\s,.\-]*'.join(map(re.escape, secret)), re.I)


class Voice:
    def __init__(self, ops, timezone_name):
        self.ops, self.zone = ops, timezone_name
        self.calls = {}

    def turn(self, call_id, role, text):
        """Hold one spoken turn and post every held turn once the call has a case. Caller takes the shared lock."""
        kind, text = KINDS.get(role), ' '.join(str(text or '').split())[:4000]
        if not kind or not text:
            return {'ok': False, 'error': 'Send role guest or assistant and text.', 'code': 'invalid_request'}
        call = self.calls.setdefault(call_id, {'turns': [], 'posted': 0})
        call['turns'].append((kind, text))
        # A second issue on the same call opens another case; turns from then on belong to it.
        case_id = self.ops.call_cases.get(call_id)
        if not case_id:
            return {'ok': True, 'posted': 0, 'held': len(call['turns'])}
        case = self.ops.case_store.get_case(case_id)
        booking = self.ops.repo.booking(case['reservation_id']) or {}
        guest = (booking.get('guest') or {}).get('firstName') or 'Guest'
        secrets = booking_secrets(self.ops, case['reservation_id'])
        posted = 0
        for kind, line in call['turns'][call['posted']:]:
            for secret in secrets:
                line = spelled(secret).sub(HIDDEN, line)
            result = self.ops.add_case_message(case_id, guest if kind == 'guest' else 'AI agent', kind, scrub(line, secrets), self.zone)
            if not result.get('ok'):
                return result
            call['posted'] += 1; posted += 1
        return {'ok': True, 'case_id': case_id, 'posted': posted}

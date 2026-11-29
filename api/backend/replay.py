"""The day's events applied to the board: record, classify, run the rules, re-run the detectors.

Gemini and ClickHouse are slow, so they run outside the shared lock; the lock is
only held while the board is read and written, which keeps phone calls moving.
"""
import re
from threading import Lock

import rules


def change_event(change, at, step):
    payload = {'at': at, 'step': step, 'explanation': change['explanation']}
    payload.update({key: change[key] for key in ('diff', 'key', 'facts') if key in change})
    return change['case_id'], change.get('event_type', 'rule_applied'), payload, change['rule_id']


def public(change):
    return {'case_id': change['case_id'], 'rule_id': change['rule_id'], 'explanation': change['explanation']}


class Replay:
    def __init__(self, store, zone, lock, snapshot_path, resolve=None, detect=None, classify=rules.classify, report=None):
        """detect(open_cases) returns detector findings; report(traces) ships traces off the request path."""
        self.store, self.zone, self.lock = store, zone, lock
        self.snapshot_path, self.resolve, self.detect = snapshot_path, resolve, detect
        self.classify, self.report = classify, report or (lambda traces: None)
        # One event at a time from click to detectors, so two quick clicks cannot apply the same event twice.
        self.serial = Lock()

    def clock(self):
        """The time on the replayed day: the latest event's, or the snapshot's."""
        cursor = self.store.meta('cursor', 0)
        if cursor:
            return self.store.meta('upcoming', [])[cursor - 1]['t']
        return re.search(r'\d{1,2}:\d{2}', self.store.meta('now', '10:00'))[0]

    def next(self):
        with self.serial:
            cursor, upcoming = self.store.meta('cursor', 0), self.store.meta('upcoming', [])
            if cursor >= len(upcoming):
                return {'ok': False, 'error': 'The day has no more events.', 'code': 'end_of_day'}
            scripted = upcoming[cursor]
            return self._apply(scripted['case'], scripted['text'], None, scripted['t'], cursor + 1)

    def event(self, case_id, text, who=None):
        with self.serial:
            return self._apply(case_id, text, who, self.clock(), None)

    def reset(self):
        with self.serial:
            with self.lock:
                seeded = self.store.reset(self.snapshot_path, self.resolve)
            traces = []
            changes, keys = self.findings(self.clock(), None, traces)
            self.report(traces)
            return {'ok': True, 'applied': 0, 'seeded': seeded, 'changes': [public(c) for c in changes], 'findings': keys}

    def seed_findings(self):
        with self.serial:
            traces = []
            changes, keys = self.findings(self.clock(), None, traces)
            self.report(traces)
            return changes, keys

    def _apply(self, case_id, text, who, at, step):
        traces = []
        with self.lock:
            case = self.store.working(self.zone).get(case_id)
        if not case:
            return {'ok': False, 'error': 'Board case not found.', 'code': 'case_not_found'}
        event_type, source = self.classify(text, case, trace=traces)
        with self.lock:
            cases = self.store.working(self.zone)
            case = cases[case_id]
            message = rules.event_message(case, text, who)
            case['msgs'].append({'t': at, **message})
            event = {'t': at, 'case': case_id, 'text': text, 'who': message['who'], 'type': event_type}
            changes = rules.run_rules(case, event, cases)
            events = [(case_id, 'message_added', {**message, 't': at, 'event_type': event_type, 'classified_by': source}, None)]
            events += [change_event(change, at, step) for change in changes]
            touched = [c for c in cases.values() if c.get('touched')]
            self.store.save(touched, events, cursor=step)
        found, keys = self.findings(at, step, traces)
        self._trace(changes, traces)
        self.report(traces)
        return {'ok': True, 'applied': self.store.meta('cursor', 0),
                'event': {'t': at, 'case': case_id, 'text': text, 'type': event_type, 'classified_by': source},
                'changes': [public(c) for c in changes + found], 'findings': keys}

    def findings(self, at, step, traces):
        """Run the detectors on the open board cases and attach what is new. ClickHouse down means no findings."""
        if not self.detect:
            return [], []
        with self.lock:
            cases = self.store.working(self.zone)
        try:
            findings = self.detect(rules.detector_inputs(cases))
        except Exception as exc:
            traces.append({'kind': 'rule', 'name': 'detectors', 'ok': False, 'detail': {'error': type(exc).__name__}})
            return [], []
        with self.lock:
            cases = self.store.working(self.zone)
            changes, _ = rules.attach_findings(findings, cases, self.store.finding_keys())
            self.store.save([c for c in cases.values() if c.get('touched')],
                            [change_event(change, at, step) for change in changes])
        self._trace(changes, traces)
        return changes, [finding['key'] for finding in findings]

    @staticmethod
    def _trace(changes, traces):
        traces += [{'kind': 'rule', 'name': change['rule_id'], 'case_id': change['case_id'],
                    'detail': {'explanation': change['explanation'], 'diff': change.get('diff'), 'key': change.get('key')}}
                   for change in changes]

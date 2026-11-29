import json
import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import detectors

BERLIN = ZoneInfo('Europe/Berlin')
TODAY = date(2026, 11, 28)
PLACE = {'unit_id': 'unt-1', 'unit_name': 'Test Studio', 'building_id': 'bld-1', 'building': 'Test front building',
         'city': 'Berlin'}
FIELDS = {'detector', 'rule_id', 'key', 'scope', 'unit_id', 'unit_name', 'building', 'building_id', 'city',
          'reservation_ids', 'urgency', 'title', 'summary', 'facts', 'related_case_ids'}


def lock_row(battery):
    return {**PLACE, 'lock_name': 'Test 11', 'battery': battery, 'lock_status': 'online',
            'last_seen': '2026-11-28T09:58:00+01:00', 'step_note': '',
            'stays': [('rsv-1', 'A Guest', TODAY, date(2026, 12, 1), '23:30')]}


def turnaround_row(clean_at):
    at = lambda hhmm: datetime.fromisoformat(f'2026-11-28T{hhmm}').replace(tzinfo=BERLIN)
    return {**PLACE, 'day': TODAY, 'out_id': 'rsv-1', 'out_guest': 'A Guest', 'booked_out': '11:00',
            'in_id': 'rsv-2', 'in_guest': 'B Guest', 'check_in': '15:00', 'in_eta': '',
            'late_until': '12:30', 'late_answered_by': 'Colleague', 'guest_leaves': at('12:30'),
            'guest_arrives': at('15:00'), 'job_id': '1', 'job_status': 'not_started', 'cleaner': 'Cleaner',
            'clean_start': at(clean_at), 'noted_clean_hours': 0, 'clean_hours': 2, 'ready_at': at('14:30'),
            'no_cleaning': False, 'cleaner_before_guest_leaves': True, 'not_ready_for_check_in': False}


class DetectorFindingTests(unittest.TestCase):
    def test_dedupe_key_is_stable_when_the_numbers_change(self):
        # The case workflow updates one board case per problem, so the key must not
        # depend on the battery level or the cleaning time that the next run sees.
        first = detectors.low_lock_battery_findings([lock_row(9)], TODAY)[0]
        later = detectors.low_lock_battery_findings([lock_row(7)], TODAY)[0]
        self.assertEqual(first['key'], later['key'])
        self.assertEqual(first['key'], 'low_lock_battery:unt-1')
        clash = detectors.turnaround_clash_findings([turnaround_row('11:30')], TODAY)[0]
        moved = detectors.turnaround_clash_findings([turnaround_row('11:45')], TODAY)[0]
        self.assertEqual(clash['key'], moved['key'])

    def test_findings_have_the_documented_shape_and_serialise(self):
        findings = (detectors.low_lock_battery_findings([lock_row(9)], TODAY)
                    + detectors.turnaround_clash_findings([turnaround_row('11:30')], TODAY))
        for finding in findings:
            self.assertEqual(set(finding), FIELDS)
            self.assertEqual(finding['rule_id'], 'detector.' + finding['detector'])
            self.assertIn(finding['urgency'], ('Urgent', 'High', 'Medium', 'Low'))
            json.dumps(finding)
        self.assertEqual(findings[0]['urgency'], 'Urgent')
        self.assertEqual(findings[1]['reservation_ids'], ['rsv-1', 'rsv-2'])


if __name__ == '__main__':
    unittest.main()

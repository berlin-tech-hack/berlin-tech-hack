import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from playbooks import policy_for


def repair_rule(policy):
    return next(r for r in policy['approval_rules'] if r['id'] == 'owner_approval_repair')


class PlaybookPolicyTest(unittest.TestCase):
    def test_lindenhof_has_300_eur_owner_limit(self):
        for pid in ('prp-0efd576848a5', 'PRP-9010', '7001.7101.7201.7301'):
            self.assertEqual(repair_rule(policy_for('heating', pid))['limit_eur'], 300)

    def test_other_property_gets_no_invented_limit(self):
        self.assertIsNone(repair_rule(policy_for('heating', 'prp-2907a8a99479'))['limit_eur'])
        self.assertIsNone(repair_rule(policy_for('heating'))['limit_eur'])

    def test_compensation_cap_is_marked_missing_and_result_is_json(self):
        policy = policy_for('wifi')
        comp = next(r for r in policy['approval_rules'] if r['id'] == 'compensation_authority')
        self.assertEqual(comp['cap'], 'not in the data')
        json.dumps(policy)
        self.assertIsNone(policy_for('nonsense'))


if __name__ == '__main__':
    unittest.main()

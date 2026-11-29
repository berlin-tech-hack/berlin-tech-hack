import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from incidents import KnownIncidents


class Repo:
    def unit(self, uid):
        return {'parent': {'front-21': 'front', 'front-11': 'front', 'back-31': 'back'}.get(uid)}


class Board:
    def __init__(self, scope='building'):
        self.scope, self.ticked, self.decided, self.said = scope, [], [], []
        self.document = {'cat': 'Heating', 'shared': {'cause': 'Pump work until 16:00'},
                         'next': {'label': 'Tell Sarah the hot water is back around 16:00', 'needs': 'click'},
                         'tasks': [{'id': 't1', 'state': 'open', 'text': 'Tell Sarah about the building work'},
                                   {'id': 't2', 'state': 'open', 'text': 'Check at 16:15 that hot water is back'}]}

    def ids(self):
        return {'S04': {'unit_id': 'front-21', 'reservation_ids': [], 'scope': self.scope}}

    def case(self, case_id, zone):
        return self.document

    def add_message(self, case_id, who, kind, text, zone):
        self.said.append(text)

    def tick_task(self, case_id, task_id, state, by):
        self.ticked.append((task_id, state, by))

    def decide(self, case_id, decision, by):
        self.decided.append((decision['way'], by))


class KnownIncidentsTest(unittest.TestCase):
    def test_a_building_cause_reaches_its_own_building_only(self):
        known = KnownIncidents(Board(), Repo(), None)
        self.assertEqual(known.find('front-11', 'heating'), {'case_id': 'S04', 'cause': 'Pump work until 16:00'})
        # The back building has its own boilers: its guests must still get the playbook, not another building's excuse.
        self.assertIsNone(known.find('back-31', 'heating'))
        self.assertIsNone(known.find('front-11', 'wifi'))

    def test_a_flat_cause_stays_in_its_flat(self):
        known = KnownIncidents(Board(scope='unit'), Repo(), None)
        self.assertIsNone(known.find('front-11', 'heating'))
        self.assertIsNotNone(known.find('front-21', 'heating'))

    def test_telling_the_guest_closes_only_the_telling(self):
        board = Board()
        KnownIncidents(board, Repo(), None).told({'case_id': 'S04', 'cause': 'Pump work until 16:00'}, 'Sarah', 'on the call')
        self.assertEqual(board.ticked, [('t1', 'done', 'AI agent, on the call')])
        self.assertEqual(board.decided, [('main', 'AI agent')])
        self.assertEqual(board.said, ['Told Sarah on the call: Pump work until 16:00.'])

    def test_a_decision_with_a_cost_stays_with_a_person(self):
        board = Board()
        board.document['next'] = {'label': 'Tell Sarah a technician comes today', 'needs': 'click', 'alt': 'Book Monday'}
        KnownIncidents(board, Repo(), None).told({'case_id': 'S04', 'cause': 'x'}, 'Sarah', 'in the chat')
        self.assertEqual(board.decided, [])


if __name__ == '__main__':
    unittest.main()

import json
import sys
import tempfile
import unittest
from pathlib import Path
from threading import RLock
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import rules
from board import BoardStore
from case_store import CaseStore
from operations import Operations
from replay import Replay
from test_operations import FakeRepository

SNAPSHOT=Path(__file__).resolve().parents[2]/'frontend'/'src'/'data'/'snapshot.json'
ZONE=ZoneInfo('Europe/Berlin')
IDS={'S02':('unt-studio-11',['rsv-daniel']),'S04':('unt-balcony-21',['rsv-sarah'])}

def gemini_down(*args,**kwargs): raise ConnectionError('quota')
def keywords(text,case,trace=None): return rules.classify(text,case,generate=gemini_down,trace=trace)
def resolve(document): return IDS.get(document['id'],(None,[]))

def lock_finding(unit_id,unit_name='Lindenhof Studio 11'):
    return {'detector':'low_lock_battery','rule_id':'detector.low_lock_battery','key':f'low_lock_battery:{unit_id}','scope':'unit',
            'unit_id':unit_id,'unit_name':unit_name,'building':'Lindenhof front building','building_id':'bld-1','city':'Berlin',
            'reservation_ids':['rsv-daniel'],'urgency':'Urgent','title':f'{unit_name}: door lock 9%',
            'summary':'The lock is at 9% battery.','facts':[['Battery','9%'],['Guest','Daniel Okafor, ETA 23:30']],'related_case_ids':[]}

class RuleTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'cases.sqlite3'
        self.board=BoardStore(self.path)
        self.board.seed(SNAPSHOT,resolve)
        self.findings=[]
        self.replay=Replay(self.board,ZONE,RLock(),SNAPSHOT,resolve,detect=lambda open_cases: self.findings,classify=keywords)

    def case(self,case_id):
        return next(c for c in self.board.board(ZONE)['snapshot']['cases'] if c['id']==case_id)

    def rows(self,case_id,event_type):
        return [e for e in self.board.events(case_id) if e['event_type']==event_type]

    def test_each_scripted_event_classifies_without_gemini(self):
        expected=['guest_followup','hazard_reported','isp_outage','guest_followup','technician_offer',
                  'guest_confirmed_fixed','hazard_reported','device_alert','device_alert']
        upcoming=json.loads(SNAPSHOT.read_text())['upcoming']
        cases=self.board.working(ZONE)
        self.assertEqual([keywords(e['text'],cases[e['case']])[0] for e in upcoming],expected)
        self.assertEqual(keywords('Anna: Any news?',cases['S01'])[1],'keywords')

    def test_a_rule_changes_the_case_once_when_the_same_event_comes_twice(self):
        self.assertEqual(self.case('S02')['urgency'],'High')
        for _ in range(2): self.replay.event('S02','Lock Lindenhof 11: battery critical (5%).')
        case=self.case('S02')
        self.assertEqual((case['urgency'],case['due']),('Urgent','before 23:30'))
        stamped=[t for t in case['tasks'] if t['rule_id']=='rule.lock_battery_before_arrival']
        self.assertEqual([t['text'] for t in stamped],['On call: change the lock batteries before 23:30',
                                                       'Brief the night phone: Daniel may need the key box backup'])
        applied=self.rows('S02','rule_applied')
        self.assertEqual(len(applied),1)
        self.assertEqual(applied[0]['rule_id'],'rule.lock_battery_before_arrival')
        payload=json.loads(applied[0]['payload'])
        self.assertEqual(payload['diff']['urgency'],['High','Urgent'])
        self.assertIn('raised from High to Urgent',payload['explanation'])
        self.assertEqual([c['rule_id'] for c in case['changes']],['rule.lock_battery_before_arrival'])

    def test_replay_walks_the_day_and_stops_at_its_end(self):
        results=[self.replay.next() for _ in range(9)]
        self.assertEqual([r['applied'] for r in results],list(range(1,10)))
        self.assertEqual(self.replay.next()['code'],'end_of_day')
        # The backend put the event in the thread at the scripted time, so the board must not append it again.
        self.assertEqual(self.case('S01')['real']['msgs'][-1],{'t':'13:30','who':'Anna','kind':'guest',
                                                               'text':'our son has a runny nose. Can you book a hotel?'})
        self.assertEqual(self.case('S09')['scope'],'building')
        self.assertIn('S05',self.case('S09')['real']['related'])

    def test_reset_restores_the_seeded_board_and_keeps_live_cases(self):
        fresh=self.board.board(ZONE)
        ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',CaseStore(self.path))
        ops.verify('call-one','ABC','Müller')
        live_id=ops.start_case('call-one','wifi')['case']['id']
        for _ in range(4): self.replay.next()
        self.board.tick_task('S01','S01-t3','done','Lena, 10:30')
        self.board.decide('S01',{'way':'main','time':'16:00'},'Lena')
        result=self.replay.reset()
        self.assertEqual((result['ok'],result['applied'],result['seeded']),(True,0,14))
        self.assertEqual(self.board.board(ZONE),fresh)
        self.assertIsNotNone(ops.case_store.get_case(live_id))
        again=[self.replay.next()['changes'] for _ in range(4)]
        self.replay.reset()
        self.assertEqual([self.replay.next()['changes'] for _ in range(4)],again)

    def test_a_hazard_on_any_case_reaches_a_team_and_never_reads_as_fixed(self):
        cases=self.board.working(ZONE)
        self.assertEqual(rules.fallback_type("It's back, the water leak started again",cases['S09']),'hazard_reported')
        self.assertEqual(rules.fallback_type('The noise is back',cases['S10']),'guest_followup')
        self.replay.event('S04','Sarah: there is a smell of gas in the kitchen')
        case=self.case('S04')
        self.assertEqual((case['urgency'],case['due']),('Urgent','now'))
        self.assertIn('pm',[t['team'] for t in case['tasks'] if t['rule_id']=='rule.hazard_needs_team_now'])

    def test_one_guests_fix_does_not_close_a_building_case_with_other_flats_open(self):
        self.replay.event('S01','Anna: the flat next door also has no heating')
        self.assertEqual(self.case('S01')['real']['related'],['S12'])
        self.replay.event('S01','Anna: it works again')
        case=self.case('S01')
        self.assertEqual((case['urgency'],case['due']),('Urgent','now'))
        self.assertIn('Book the heating technician',[t['text'] for t in case['tasks'] if t['state']=='open'])

    def test_a_finding_attaches_to_the_case_of_its_flat_instead_of_a_new_one(self):
        self.findings=[lock_finding('unt-studio-11')]
        self.replay.seed_findings(); self.replay.seed_findings()
        cases=self.board.board(ZONE)['snapshot']['cases']
        self.assertEqual(len(cases),14)
        self.assertEqual([e['rule_id'] for e in self.case('S02')['evidence']],['detector.low_lock_battery'])
        self.assertEqual(len(self.rows('S02','finding_attached')),1)
        # A flat nobody reported gets a case of its own, once, with a first task stamped by the detector.
        self.findings=[lock_finding('unt-elsewhere','Kanalblick Loft')]
        self.replay.seed_findings(); self.replay.seed_findings()
        opened=[c for c in self.board.board(ZONE)['snapshot']['cases'] if c['found']=='data' and c['id'].startswith('AI-')]
        self.assertEqual(len(opened),1)
        self.assertEqual(opened[0]['tasks'][0]['rule_id'],'detector.low_lock_battery')

if __name__=='__main__': unittest.main()

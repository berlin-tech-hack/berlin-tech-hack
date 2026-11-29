import sys
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from board import BoardStore
from case_store import CaseStore
from operations import Operations
from staff_http import foreign_origin, json_object
from test_operations import FakeRepository

SNAPSHOT=Path(__file__).resolve().parents[2]/'frontend'/'src'/'data'/'snapshot.json'
ZONE=ZoneInfo('Europe/Berlin')

class BoardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'cases.sqlite3'
        self.board=BoardStore(self.path)
        def unreachable(document): raise ConnectionError('ClickHouse is down')
        self.seeded=self.board.seed(SNAPSHOT,unreachable)

    def case(self,case_id):
        return next(c for c in self.board.board(ZONE)['snapshot']['cases'] if c['id']==case_id)

    def test_seeding_survives_missing_clickhouse_and_runs_once(self):
        self.assertEqual(self.seeded,14)
        self.board.tick_task('S01','S01-t3','done','Lena, 10:00')
        self.assertEqual(BoardStore(self.path).seed(SNAPSHOT),0)
        self.assertEqual(len(self.board.board(ZONE)['snapshot']['cases']),14)
        self.assertEqual(self.case('S01')['tasks'][2]['state'],'done')
        self.assertEqual(self.case('S04')['scope'],'building')

    def test_task_tick_and_decision_persist_and_undo(self):
        self.assertTrue(self.board.tick_task('S01','S01-t4','done','Lena, 10:00')['ok'])
        self.assertEqual(self.case('S01')['tasks'][3]['by'],'Lena, 10:00')
        self.board.tick_task('S01','S01-t4','open',None)
        self.assertEqual(self.case('S01')['tasks'][3]['state'],'open')
        self.assertNotIn('by',self.case('S01')['tasks'][3])
        self.assertEqual(self.board.tick_task('S02','S01-t4','done','Lena').get('code'),'task_not_found')

        self.assertTrue(self.board.decide('S01',{'way':'main','time':'16:00'},'Lena')['ok'])
        self.assertEqual(self.board.decide('S01',{'way':'alt','time':None},'Lena').get('code'),'decision_taken')
        self.assertEqual(BoardStore(self.path).board(ZONE)['decisions'],{'S01':{'way':'main','time':'16:00'}})
        self.assertTrue(self.board.decide('S01',None,'Lena')['ok'])
        self.assertEqual(self.board.board(ZONE)['decisions'],{})
        kinds=[event['event_type'] for event in self.board.events('S01')]
        self.assertEqual(kinds,['case_seeded','task_ticked','task_ticked','decision_taken','decision_undone'])

    def test_reply_lands_in_the_thread(self):
        before=len(self.case('S03')['real']['msgs'])
        replied=self.board.reply('S03','Hi Camille, we are on it.','Lena',ZONE)
        self.assertEqual(replied['case']['real']['msgs'][-1]['kind'],'staff')
        self.assertEqual(len(self.case('S03')['real']['msgs']),before+1)

class GuardTests(unittest.TestCase):
    def test_cross_site_post_is_refused_and_bad_json_detected(self):
        self.assertTrue(foreign_origin('POST','https://evil.example'))
        self.assertFalse(foreign_origin('POST','http://localhost:5173'))
        self.assertFalse(foreign_origin('POST',''))
        self.assertIsNone(json_object(b'{not json'))
        self.assertIsNone(json_object(b'[1]'))
        self.assertEqual(json_object(b''),{})

class LiveMessageTests(unittest.TestCase):
    def test_message_on_a_live_case_shows_in_its_history(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',CaseStore(Path(temp.name)/'cases.sqlite3'))
        ops.verify('call-one','ABC','Müller')
        case_id=ops.start_case('call-one','wifi')['case']['id']
        result=ops.add_case_message(case_id,'A','guest','The router light is red.')
        self.assertTrue(result['ok'])
        self.assertEqual(result['case']['history'][-1],{'at':result['case']['history'][-1]['at'],'who':'A','kind':'guest','text':'The router light is red.'})
        self.assertEqual(ops.add_case_message('case_missing','A','guest','hi').get('code'),'case_not_found')

if __name__=='__main__': unittest.main()

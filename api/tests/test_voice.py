import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from case_store import CaseStore
from operations import Operations
from test_operations import FakeRepository
from voice import Voice

CALL='a'*32

class VoiceTests(unittest.TestCase):
    def make(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store=CaseStore(Path(temp.name)/'cases.sqlite3')
        ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',store)
        return store,ops,Voice(ops,'Europe/Berlin')

    def test_spoken_turns_wait_for_the_case_and_land_in_order_without_credentials(self):
        store,ops,voice=self.make()
        self.assertEqual(voice.turn(CALL,'guest','My Wi-Fi is down, booking 123, Müller.')['posted'],0)
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        case_id=ops.start_case(CALL,'wifi')['case']['id']
        voice.turn(CALL,'assistant','The network is demo-net and the password is secret.')
        voice.turn(CALL,'assistant','Your door code is 246810.')
        voice.turn(CALL,'assistant','I will spell it: S, e, c, r, e, t. And the door: 2 4 6 8 1 0.')
        dump=str(store.detail(case_id)['events'])
        self.assertNotIn('S, e, c',dump); self.assertNotIn('2 4 6',dump)
        self.assertNotIn('secret',dump); self.assertNotIn('246810',dump)
        lines=[line for line in ops.staff_case(case_id)['case']['history'] if line['kind'] in ('guest','auto') and line['who']]
        self.assertEqual([line['who'] for line in lines][-4:],['A','AI agent','AI agent','AI agent'])
        self.assertTrue(lines[-4]['text'].startswith('My Wi-Fi is down'))
        self.assertIn('demo-net',lines[-3]['text'])

    def test_verified_supported_problem_opens_live_case_even_without_llm_tool_call(self):
        store,ops,voice=self.make()
        self.assertEqual(voice.turn(CALL,'guest','My Wi-Fi is not working on any device.')['posted'],0)
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        result=voice.turn(CALL,'assistant','I will help you check it.')
        self.assertTrue(result['auto_started'])
        self.assertEqual(result['posted'],2)
        case=store.get_case(result['case_id'])
        self.assertEqual((case['issue_type'],case['status']),('wifi','open'))
        self.assertEqual(ops.staff_cases()['cases'][0]['holder'],'ai')

    def test_credential_question_does_not_open_problem_case(self):
        store,ops,voice=self.make()
        voice.turn(CALL,'guest','What is the Wi-Fi password?')
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        result=voice.turn(CALL,'assistant','I can retrieve that for you.')
        self.assertNotIn('case_id',result)
        self.assertEqual(store.active_cases(),[])

if __name__=='__main__': unittest.main()

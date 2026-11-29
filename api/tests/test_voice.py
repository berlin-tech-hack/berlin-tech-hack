import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from case_store import CaseStore
from operations import Operations
from test_operations import FakeRepository
from voice import Voice, browser_call, livekit_token

CALL='a'*32

class VoiceTests(unittest.TestCase):
    def test_spoken_turns_wait_for_the_case_and_land_in_order_without_credentials(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store=CaseStore(Path(temp.name)/'cases.sqlite3')
        ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',store)
        voice=Voice(ops,'Europe/Berlin')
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

    def test_browser_call_token_names_no_booking_and_binds_only_a_current_stay(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',CaseStore(Path(temp.name)/'cases.sqlite3'))
        for reservation_id in ('rsv-unknown',None):
            refused=browser_call(ops,reservation_id,'wss://lk','key','sekret','agent')
            self.assertFalse(refused['ok']); self.assertNotIn('token',refused)
        later=Operations(FakeRepository(),'2026-12-05T10:00:00+01:00',CaseStore(Path(temp.name)/'later.sqlite3'))
        self.assertFalse(browser_call(later,'rsv-1','wss://lk','key','sekret','agent')['ok'])
        call=browser_call(ops,'rsv-1','wss://lk','key','sekret','agent')
        head,body,_=call['token'].split('.')
        claims=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
        self.assertEqual(json.loads(claims['roomConfig']['agents'][0]['metadata']),{'call_id':call['call_id'],'pre_verified':True,'guest_first_name':'A'})
        self.assertEqual(claims['video']['room'],'arbio-call-'+call['call_id'])
        self.assertNotIn('rsv-1',json.dumps(claims)); self.assertNotIn('Müller',json.dumps(claims,ensure_ascii=False))
        self.assertEqual(call['token'],livekit_token('key','sekret',claims))
        # The call reaches its own booking's tools without verify_guest, and its cases count as calls, not chats.
        self.assertEqual(ops.wifi_credentials(call['call_id'])['password'],'secret')
        case_id=ops.start_case(call['call_id'],'wifi')['case']['id']
        self.assertEqual(ops.case_store.get_case(case_id)['reservation_id'],'rsv-1')
        self.assertNotIn(call['call_id'],ops.chats)

if __name__=='__main__': unittest.main()

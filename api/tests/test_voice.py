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
    def make(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store=CaseStore(Path(temp.name)/'cases.sqlite3')
        ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',store)
        return store,ops,Voice(ops,'Europe/Berlin')

    def test_unverified_call_is_live_from_first_turn_and_done_on_disconnect(self):
        store,ops,voice=self.make()
        started=voice.start(CALL)
        live=ops.staff_cases()['cases']
        self.assertEqual(len(live),1)
        self.assertEqual((live[0]['id'],live[0]['issue_type'],live[0]['due']),
                         (started['case']['id'],'voice_call','live call'))
        self.assertIn('waiting to identify',live[0]['history'][0]['text'].casefold())
        turn=voice.turn(CALL,'assistant','Welcome to Arbio support.')
        self.assertEqual(turn['case_id'],started['case']['id'])
        ended=voice.end(CALL)
        self.assertTrue(ended['resolved'])
        self.assertEqual(store.active_cases(),[])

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

    def test_every_call_is_visible_without_inventing_a_problem_case(self):
        store,ops,voice=self.make()
        started=voice.turn(CALL,'guest','What is the Wi-Fi password?')
        self.assertEqual(store.get_case(started['case_id'])['issue_type'],'voice_call')
        self.assertEqual(len(store.active_cases()),1)
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        result=voice.turn(CALL,'assistant','I can retrieve that for you.')
        self.assertEqual(result['case_id'],started['case_id'])
        self.assertEqual(store.get_case(result['case_id'])['issue_type'],'voice_call')
        voice.end(CALL)
        self.assertEqual(store.active_cases(),[])

    def test_successful_read_answers_stay_on_one_call_record_then_move_to_done(self):
        store,ops,voice=self.make()
        started=voice.turn(CALL,'guest','Please confirm my check-in date and time.')
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        self.assertTrue(ops.reservation(CALL)['ok']); ops.mark_answer_pending(CALL)
        first=voice.turn(CALL,'assistant','Your check-in is November 28 at 3 PM.')
        self.assertEqual(first['case_id'],started['case_id'])
        self.assertEqual(store.get_case(first['case_id'])['status'],'resolved')

        voice.turn(CALL,'guest','What is the Wi-Fi password?')
        self.assertTrue(ops.wifi_credentials(CALL)['ok']); ops.mark_answer_pending(CALL)
        second=voice.turn(CALL,'assistant','The network is demo-net and I have the password.')
        self.assertEqual(second['case_id'],first['case_id'])
        voice.end(CALL)
        case=store.get_case(second['case_id'])
        self.assertEqual(case['status'],'resolved')
        handled=ops.handled_today(case['resolved_at'][:10])['items']
        self.assertEqual(len(handled),1)
        self.assertEqual(handled[0]['case']['status'],'resolved')
        self.assertTrue(any(event['kind']=='guest' for event in handled[0]['case']['history']))
        self.assertTrue(any(event['kind']=='auto' for event in handled[0]['case']['history']))

    def test_browser_call_answer_is_one_done_line_and_a_later_problem_gets_its_own_case(self):
        store,ops,voice=self.make()
        call=browser_call(ops,'rsv-1','wss://lk','key','sekret','agent')['call_id']
        live=voice.start(call)['case']['id']
        self.assertEqual(store.get_case(live)['reservation_id'],'rsv-1')
        voice.turn(call,'assistant','Hi A, this is Arbio Customer Support.')
        voice.turn(call,'guest','What is the Wi-Fi password?')
        self.assertTrue(ops.wifi_credentials(call)['ok']); ops.mark_answer_pending(call,'Wi-Fi details given on the guest call')
        voice.turn(call,'assistant','The network is demo-net and the password is secret.')
        self.assertNotIn('secret',str(store.detail(live)['events']))
        heating=ops.start_case(call,'heating')['case']['id']
        self.assertNotEqual(heating,live)
        voice.turn(call,'guest','The radiators are cold.')
        voice.end(call)
        day=store.get_case(live)['resolved_at'][:10]
        self.assertEqual([item['text'] for item in ops.handled_today(day)['items']],['Wi-Fi details given on the guest call'])
        self.assertIn('radiators',str(store.detail(heating)['events']))

    def test_calling_back_about_an_open_issue_resumes_it(self):
        store,ops,voice=self.make()
        first=browser_call(ops,'rsv-1','wss://lk','key','sekret','agent')['call_id']
        voice.start(first); earlier=ops.start_case(first,'heating')['case']['id']
        again=browser_call(ops,'rsv-1','wss://lk','key','sekret','agent')['call_id']
        voice.start(again)
        resumed=ops.start_case(again,'heating')
        self.assertTrue(resumed['ok']); self.assertEqual(resumed['case']['id'],earlier)

    def test_problem_case_supersedes_pending_information_record(self):
        store,ops,voice=self.make()
        voice.turn(CALL,'guest','My Wi-Fi is not working.')
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        self.assertTrue(ops.reservation(CALL)['ok']); ops.mark_answer_pending(CALL)
        result=voice.turn(CALL,'assistant','I will troubleshoot it with you.')
        self.assertEqual(store.get_case(result['case_id'])['issue_type'],'wifi')
        self.assertNotIn(CALL,ops.pending_answers)
        self.assertEqual(len([case for case in store.active_cases() if case['issue_type']=='voice_info']),0)

    def test_information_and_unknown_requests_are_visible_without_blocking_a_later_problem(self):
        store,ops,voice=self.make()
        voice.turn(CALL,'guest','Is there parking at the apartment?')
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        answered=ops.record_answered_question(CALL)
        posted=voice.turn(CALL,'assistant','I found the reviewed parking information.')
        self.assertEqual((answered['case']['status'],posted['posted']),('open',2))
        voice.end(CALL)
        self.assertEqual(store.get_case(answered['case']['id'])['status'],'resolved')
        self.assertIn('parking',str(store.detail(answered['case']['id'])['events']).casefold())

        problem=voice.turn(CALL,'guest','The Wi-Fi is not working on any device.')
        self.assertTrue(problem['auto_started'])
        self.assertEqual(store.get_case(problem['case_id'])['issue_type'],'wifi')

    def test_human_follow_up_language_opens_catch_all_when_llm_skips_the_tool(self):
        store,ops,voice=self.make()
        voice.turn(CALL,'guest',"Hello, I'm having an issue with the bathroom.")
        self.assertTrue(ops.verify(CALL,'123','Müller')['ok'])
        # A no-match knowledge lookup can open the ticket before the model gives it a useful title.
        self.assertEqual(ops.handoff_question(CALL)['ticket']['title'],'Answer the guest question')
        result=voice.turn(CALL,'assistant','I cannot safely answer that. Human support will follow up.')
        case=store.get_case(result['case_id']); ticket=store.detail(case['id'])['ticket']
        self.assertTrue(result['auto_started'])
        self.assertEqual((case['issue_type'],case['status']),('guest_question','escalated'))
        self.assertEqual((ticket['team'],ticket['priority']),('guest_communication','normal'))
        self.assertEqual(ticket['title'],'Bathroom issue')

if __name__=='__main__': unittest.main()

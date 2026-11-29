import json
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event, RLock, Thread
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import telemetry
from case_store import CaseStore
from chat import Chat
from operations import Operations
from test_operations import FakeRepository

class TwoGuests(FakeRepository):
    # A second current stay in another flat, with its own Wi-Fi and door code.
    other={**FakeRepository.r,'resourceId':'rsv-2','unitResourceId':'unt-2','listingName':'Other flat','guest':{'firstName':'B','lastName':'Other'}}
    other_unit={**FakeRepository.u,'resourceId':'unt-2','profile':{'name':'Other flat','wifiDetails':{'ssid':'other-net','password':'other-pass-77'}}}
    def reservations(self): return [self.r,self.other]
    def booking(self,rid): return {'rsv-1':self.r,'rsv-2':self.other}.get(rid)
    def unit(self,uid): return {'unt-1':self.u,'unt-2':self.other_unit}.get(uid)
    def access_codes(self,reservation_id):
        codes=super().access_codes(reservation_id)
        if reservation_id=='rsv-2': codes[0]['code']='975310'
        return codes

def call(name,**args): return {'functionCall':{'name':name,'args':args}}
def said(text): return [{'text':text}]

class ChatTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.store=CaseStore(Path(temp.name)/'cases.sqlite3')
        self.ops=Operations(TwoGuests(),'2026-11-28T10:00:00+01:00',self.store)
        self.script=[]; self.seen=[]
        self.chat=Chat(self.ops,RLock(),'Europe/Berlin',generate=self.fake_gemini)
        trace=mock.patch.object(telemetry,'log_trace'); self.trace=trace.start(); self.addCleanup(trace.stop)
        mirror=mock.patch.object(telemetry,'mirror_case_events'); mirror.start(); self.addCleanup(mirror.stop)

    def fake_gemini(self,contents,**kwargs):
        self.seen.append(json.dumps(contents))
        parts=self.script.pop(0)
        if callable(parts): parts=parts(contents)
        return {'candidates':[{'content':{'role':'model','parts':parts}}]}

    def tool_results(self):
        return [part['functionResponse']['response'] for thread in self.chat.threads.values()
                for content in thread['history'] for part in content['parts'] if 'functionResponse' in part]

    def staff_side(self):
        events=[event for case in self.store.resolved_between('0','9')+self.store.active_cases() for event in self.store.detail(case['id'])['events']]
        return json.dumps(events)+json.dumps([c.kwargs for c in self.trace.call_args_list])+json.dumps([c.args for c in self.trace.call_args_list])

    def test_thread_reads_only_its_own_reservation(self):
        reply=lambda contents:said('Network demo-net, password '+contents[-1]['parts'][0]['functionResponse']['response']['password'])
        self.script=[[call('get_wifi_credentials')],reply]
        first=self.chat.turn('rsv-1',None,'What is the wifi password?')
        self.assertTrue(first['ok']); self.assertIn('secret',first['reply'])
        self.assertNotIn('other-pass-77',json.dumps(self.tool_results()))
        # The thread cannot be pointed at another booking, and no turn reaches Gemini when it is.
        refused=self.chat.turn('rsv-2',first['thread_id'],'And the other flat?')
        self.assertFalse(refused['ok']); self.assertEqual(refused['code'],'thread_mismatch')
        self.assertEqual(len(self.seen),2)
        # Access codes and cases are scoped the same way: the other booking's code never appears.
        self.script=[[call('get_guest_access_instructions')],said('Here is your code.')]
        self.chat.turn('rsv-1',first['thread_id'],'How do I get in?')
        released=json.dumps(self.tool_results())
        self.assertIn('246810',released); self.assertNotIn('975310',released)

    def test_another_reservations_case_is_refused(self):
        self.script=[[call('start_support_case',issue_type='access')],said('Let us check.')]
        theirs=self.chat.turn('rsv-2',None,'The door does not open.')
        self.script=[[call('get_backup_key',case_id=theirs['case_id']),call('get_case_status',case_id=theirs['case_id'])],said('Sorry.')]
        self.chat.turn('rsv-1',None,'Give me the key box code.')
        results=self.tool_results()[-2:]
        self.assertEqual([r.get('code') for r in results],['case_not_found','case_not_found'])

    def test_not_current_reservation_cannot_open_a_thread(self):
        result=self.chat.turn('rsv-unknown',None,'What is the wifi password?')
        self.assertFalse(result['ok']); self.assertEqual(self.seen,[])

    def test_simple_answers_stay_on_one_card_until_the_guest_ends_the_chat(self):
        self.script=[[call('get_wifi_credentials')],said('Network demo-net, password secret.')]
        first=self.chat.turn('rsv-1',None,'What is the wifi password?')
        self.assertFalse(first['resolved'])
        self.assertEqual(self.ops.handled_today()['items'],[])
        self.script=[[call('get_reservation')],said('Check-out is at 11:00.')]
        second=self.chat.turn('rsv-1',first['thread_id'],'And when is check-out?')
        self.assertEqual(second['case_id'],first['case_id'])
        self.assertEqual(len(self.store.active_cases()),1)
        self.script=[said('You are welcome. Goodbye!')]
        ended=self.chat.turn('rsv-1',first['thread_id'],"Thanks, that's all.")
        self.assertTrue(ended['resolved'])
        items=self.ops.handled_today()['items']
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['id'],first['case_id'])
        self.assertNotIn('secret',self.staff_side())

    def test_chat_is_live_on_the_board_while_the_assistant_is_working(self):
        generating, release, result = Event(), Event(), {}
        def slow_reply(contents, **kwargs):
            generating.set()
            release.wait(2)
            return {'candidates':[{'content':{'role':'model','parts':said('I can help with that.')}}]}
        self.chat.generate=slow_reply
        worker=Thread(target=lambda: result.update(self.chat.turn('rsv-1',None,'Can you confirm my stay?')))
        worker.start()
        self.assertTrue(generating.wait(1))
        live=self.ops.staff_cases()['cases']
        self.assertEqual(len(live),1)
        self.assertEqual((live[0]['issue_type'],live[0]['title'],live[0]['due']),
                         ('chat_thread','Guest chat: live now','live chat'))
        self.assertEqual(live[0]['history'][-1]['text'],'Can you confirm my stay?')
        release.set(); worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertFalse(result['resolved'])
        case_id=result['case_id']
        self.chat.generate=lambda contents,**kwargs:{'candidates':[{'content':{'role':'model','parts':said('Here is the follow-up.')}}]}
        follow_up=self.chat.turn('rsv-1',result['thread_id'],'I have one more question.')
        self.assertEqual(follow_up['case_id'],case_id)
        self.assertEqual(len(self.store.active_cases()),1)
        self.chat.generate=lambda contents,**kwargs:{'candidates':[{'content':{'role':'model','parts':said('Goodbye!')}}]}
        ended=self.chat.turn('rsv-1',result['thread_id'],"That's all, goodbye.")
        self.assertTrue(ended['resolved'])
        self.assertEqual(ended['case_id'],case_id)
        self.assertEqual(self.store.active_cases(),[])
        completed=self.ops.handled_today()['items'][0]['case']
        self.assertEqual(completed['title'],'Guest chat: completed')
        spoken=[line['text'] for line in completed['history']]
        self.assertLess(spoken.index('Can you confirm my stay?'),spoken.index('I can help with that.'))

    def test_no_credential_reaches_case_events_or_traces(self):
        thread=None
        def step(name,**args):
            return lambda contents:[call(name,case_id=self.chat.threads[thread]['case_id'],**args)]
        self.script=[[call('get_wifi_credentials')],said('Network demo-net, password secret. Code 246810 for the door.')]
        thread=self.chat.turn('rsv-1',None,'wifi password and door code?')['thread_id']
        self.script=[[call('start_support_case',issue_type='wifi')],
                     step('record_case_step',step_id='confirm_scope',outcome='all_devices',notes='guest typed secret and 246810'),
                     step('record_case_step',step_id='confirm_ssid',outcome='correct_ssid',notes=''),
                     step('record_case_step',step_id='power_cycle_router',outcome='completed',notes=''),
                     step('record_case_step',step_id='retest_connection',outcome='unresolved',notes=''),
                     step('escalate_case',summary='Wi-Fi down on all devices, password secret tried.'),
                     said('I opened a maintenance ticket. Your password is still secret.')]
        result=self.chat.turn('rsv-1',thread,'It does not work with password secret on all devices, I restarted the router, still broken.')
        self.assertTrue(result['escalated'])
        case=self.ops.staff_case(result['case_id'])['case']
        history=json.dumps(case)
        self.assertIn('Sent the Wi-Fi details in the chat.',history)
        self.assertEqual(len(case['troubleshooting']),4)
        for credential in ('secret','246810'):
            self.assertNotIn(credential,history); self.assertNotIn(credential,self.staff_side())

    def test_gemini_outage_hands_the_thread_to_a_person(self):
        def down(contents,**kwargs): raise TimeoutError()
        self.chat.generate=down
        result=self.chat.turn('rsv-1',None,"Hello, I'm having an issue with the bathroom.")
        self.assertTrue(result['ok']); self.assertTrue(result['escalated'])
        self.assertTrue(result['reply'].startswith('Thank'))
        case=self.ops.staff_cases()['cases'][0]
        self.assertEqual(case['holder'],'person')
        self.assertEqual(case['title'],'Bathroom issue')
        self.assertNotIn('not solved',case['title'])
        self.store.retitle_ticket(result['case_id'],'Reply to the guest chat')
        self.assertEqual(self.ops.staff_case(result['case_id'])['case']['title'],case['title'])

    def test_model_supplies_a_short_handoff_summary_and_can_refine_it(self):
        self.script=[[call('handoff_guest_request',summary='Bathroom plumbing issue')],said('A colleague will follow up here.')]
        first=self.chat.turn('rsv-1',None,"Hello, I'm having an issue with the bathroom.")
        self.assertTrue(first['escalated'])
        self.assertEqual(self.ops.staff_case(first['case_id'])['case']['title'],'Bathroom plumbing issue')
        self.script=[[call('handoff_guest_request',summary='Bathroom sink leaking')],said('I have added that detail.')]
        second=self.chat.turn('rsv-1',first['thread_id'],'The sink is leaking under the cabinet.')
        self.assertEqual(second['case_id'],first['case_id'])
        self.assertEqual(self.ops.staff_case(first['case_id'])['case']['title'],'Bathroom sink leaking')

    def test_chat_case_reads_as_a_chat_and_a_phone_case_as_a_call(self):
        from datetime import datetime, timedelta, timezone
        from zoneinfo import ZoneInfo
        from playbooks import playbook
        from staff_view import board_case
        self.ops.bind('c'*32,'rsv-2'); self.ops.verify('p'*32,'123','Müller')
        chat=self.ops.start_case('c'*32,'wifi')['case']['id']; phone=self.ops.start_case('p'*32,'wifi')['case']['id']
        later=datetime.now(timezone.utc)+timedelta(hours=1)
        def view(case_id):
            detail=self.store.detail(case_id)
            return board_case(detail,self.ops.repo.booking(detail['case']['reservation_id']),'Flat','Berlin',playbook('wifi'),ZoneInfo('Europe/Berlin'),now=later)
        quiet,dropped=view(chat),view(phone)
        self.assertEqual((quiet['status'],quiet['title'],quiet['due']),('open','Wi-Fi connectivity: guest in the chat','live chat'))
        self.assertEqual(quiet['history'][0]['text'],"Answered the guest's message and started the playbook.")
        self.assertEqual((dropped['status'],dropped['title']),('call_dropped','Wi-Fi connectivity: call ended early'))
        self.assertEqual(dropped['history'][0]['text'],'Answered the call, verified the booking and started the playbook.')
        for call_id,case_id in (('c'*32,chat),('p'*32,phone)):
            for step,outcome in (('confirm_scope','all_devices'),('confirm_ssid','correct_ssid'),('power_cycle_router','completed'),('retest_connection','unresolved')):
                self.ops.record_case_step(call_id,case_id,step,outcome)
            self.ops.escalate_support_case(call_id,case_id,'Wi-Fi still down on all devices.')
        self.assertEqual(view(chat)['title'],'Wi-Fi connectivity: not solved in the chat')
        self.assertNotIn('phone',view(chat)['suggested_reply'])
        self.assertEqual(view(phone)['title'],'Wi-Fi connectivity: not solved on the call')
        self.assertIn('patience on the phone',view(phone)['suggested_reply'])

    def test_playbook_case_solved_in_chat_says_so_in_done_today(self):
        self.ops.bind('c'*32,'rsv-1')
        case=self.ops.start_case('c'*32,'wifi')['case']['id']
        for step,outcome in (('confirm_scope','one_device'),('confirm_ssid','correct_ssid'),('power_cycle_router','completed'),('retest_connection','resolved')):
            self.ops.record_case_step('c'*32,case,step,outcome)
        self.ops.resolve_support_case('c'*32,case,'Router restart fixed it.')
        self.assertEqual([i['text'] for i in self.ops.handled_today()['items']],['Wi-Fi connectivity solved in the guest chat'])

if __name__=='__main__': unittest.main()

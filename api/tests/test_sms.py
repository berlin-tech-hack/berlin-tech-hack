import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import sms
from case_store import CaseStore
from operations import Operations
from test_operations import FakeRepository

class FakeSender:
    def __init__(self,result=None): self.calls=[]; self.result=result or {'sent':True,'to':'***0199'}
    def __call__(self,phone,text): self.calls.append((phone,text)); return self.result

class SmsWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.store=CaseStore(Path(temp.name)/'cases.sqlite3'); self.sender=FakeSender()
        self.ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',self.store,self.sender)
        self.assertTrue(self.ops.verify('call-one','ABC','Müller')['ok'])

    def escalated_wifi_case(self):
        case_id=self.ops.start_case('call-one','wifi')['case']['id']
        for step,outcome in (('confirm_scope','all_devices'),('confirm_ssid','correct_ssid'),('power_cycle_router','completed'),('retest_connection','unresolved')):
            self.assertTrue(self.ops.record_case_step('call-one',case_id,step,outcome,'')['ok'])
        self.assertTrue(self.ops.escalate_support_case('call-one',case_id,'Wi-Fi remains offline after the router restart.')['ok'])
        return case_id

    def test_unverified_call_cannot_send(self):
        for case_id in ('','case_x'):
            self.assertEqual(self.ops.send_guest_sms('stranger',case_id,'wifi').get('code'),'verification_required')
        self.assertEqual(self.sender.calls,[])

    def test_case_of_another_reservation_is_refused(self):
        other=self.store.create_case('rsv-other','unt-1',{'issue_type':'wifi','id':'wifi','version':1},'call-x')[0]['id']
        self.assertEqual(self.ops.send_guest_sms('call-one',other,'ticket_summary').get('code'),'case_not_found')
        self.assertEqual(self.ops.send_guest_sms('call-one',other,'wifi').get('code'),'case_not_found')
        self.assertEqual(self.sender.calls,[])

    def test_backup_access_waits_for_the_playbook_gate(self):
        case_id=self.ops.start_case('call-one','access')['case']['id']
        self.assertEqual(self.ops.send_guest_sms('call-one',case_id,'backup_access').get('code'),'backup_not_authorized')
        self.assertEqual(self.sender.calls,[])
        for step,outcome in (('access_safety_check','safe'),('access_identify_problem','keypad_unresponsive'),('access_safe_retry','lock_unresponsive'),('access_retest','unresolved')):
            self.assertTrue(self.ops.record_case_step('call-one',case_id,step,outcome,'')['ok'])
        sent=self.ops.send_guest_sms('call-one',case_id,'backup_access')
        self.assertTrue(sent['sent']); self.assertIn('1357',self.sender.calls[0][1])

    def test_wifi_text_is_composed_by_the_server_and_sent_once(self):
        first=self.ops.send_guest_sms('call-one','','wifi')
        again=self.ops.send_guest_sms('call-one','','wifi')
        self.assertTrue(first['sent']); self.assertTrue(again['already_sent'])
        self.assertEqual(len(self.sender.calls),1)
        self.assertIn('demo-net',self.sender.calls[0][1]); self.assertIn('secret',self.sender.calls[0][1])
        self.assertNotIn('secret',str(first))

    def test_ticket_summary_needs_a_ticket_then_names_it(self):
        case_id=self.ops.start_case('call-one','wifi')['case']['id']
        self.assertEqual(self.ops.send_guest_sms('call-one',case_id,'ticket_summary').get('code'),'ticket_required')
        for step,outcome in (('confirm_scope','all_devices'),('confirm_ssid','correct_ssid'),('power_cycle_router','completed'),('retest_connection','unresolved')):
            self.ops.record_case_step('call-one',case_id,step,outcome,'')
        self.ops.escalate_support_case('call-one',case_id,'Wi-Fi remains offline after the router restart.')
        self.assertTrue(self.ops.send_guest_sms('call-one',case_id,'ticket_summary')['sent'])
        self.assertIn('Wi-Fi remains offline',self.sender.calls[-1][1])

    def test_failed_send_is_reported_and_can_be_retried(self):
        self.sender.result={'sent':False,'to':None,'error':'sms_not_configured'}
        failed=self.ops.send_guest_sms('call-one','','wifi')
        self.assertEqual((failed['ok'],failed['sent'],failed['code']),(False,False,'sms_not_configured'))
        self.sender.result={'sent':True,'to':'***0199'}
        self.assertTrue(self.ops.send_guest_sms('call-one','','wifi')['sent'])

    def test_no_secret_reaches_the_audit_row_or_the_case_timeline(self):
        case_id=self.escalated_wifi_case()
        self.ops.send_guest_sms('call-one',case_id,'wifi'); self.ops.send_guest_sms('call-one',case_id,'wifi')
        self.ops.send_guest_sms('call-one',case_id,'ticket_summary')
        audit=str(self.store.security_events('rsv-1'))
        events=[event for event in self.store.detail(case_id)['events'] if event['event_type']=='guest_sms_sent']
        self.assertEqual([event['step_id'] for event in events],['wifi','ticket_summary'])
        for secret in ('secret','1357','demo-net','private'):
            self.assertNotIn(secret,audit); self.assertNotIn(secret,str(events))
        self.assertIn('sms_sent_wifi',audit)

    def test_staff_reply_text_goes_to_the_reservation_guest(self):
        self.assertEqual(self.ops.text_guest('rsv-1','On our way.')['sent'],True)
        self.assertEqual(self.sender.calls[-1],('private','On our way.'))
        self.assertEqual(self.ops.text_guest(None,'x'),{'sent':False,'to':None,'error':'phone_unavailable'})

class VonageSenderTests(unittest.TestCase):
    ENV={'VONAGE_API_KEY':'key','VONAGE_API_SECRET':'shh','VONAGE_DEMO_TO':'','VONAGE_FROM':''}

    def send(self,phone,env=None,status='0'):
        seen=[]
        def fake(request,timeout):
            seen.append(request); return io.BytesIO(json.dumps({'messages':[{'status':status}]}).encode())
        with mock.patch.dict('os.environ',{**self.ENV,**(env or {})}),mock.patch('urllib.request.urlopen',fake):
            return sms.send_sms(phone,'hello'),seen

    def test_missing_keys_give_sms_not_configured_without_a_request(self):
        with mock.patch.dict('os.environ',{'VONAGE_API_KEY':'','VONAGE_API_SECRET':''}),mock.patch('urllib.request.urlopen') as opened:
            self.assertEqual(sms.send_sms('+49 170 1234567','x'),{'sent':False,'to':None,'error':'sms_not_configured'})
        opened.assert_not_called()

    def test_demo_override_replaces_the_recipient(self):
        result,seen=self.send('+49 170 1234567',{'VONAGE_DEMO_TO':'+44 7700 900123'})
        self.assertEqual(parse_qs(seen[0].data.decode())['to'],['447700900123'])
        self.assertEqual(result,{'sent':True,'to':'***0123'})

    def test_guest_number_is_used_without_override(self):
        result,seen=self.send('+49 170 1234567')
        form=parse_qs(seen[0].data.decode())
        self.assertEqual((form['to'],form['from']),(['491701234567'],['Arbio']))
        self.assertNotIn('1234567',str(result))

    def test_rejected_message_is_not_reported_as_sent(self):
        result,_=self.send('+49 170 1234567',status='4')
        self.assertEqual((result['sent'],result['error']),(False,'vonage_status_4'))

    def test_network_failure_never_raises(self):
        with mock.patch.dict('os.environ',self.ENV),mock.patch('urllib.request.urlopen',side_effect=OSError('down')):
            self.assertEqual(sms.send_sms('+491701234567','x')['error'],'sms_send_failed')

if __name__=='__main__': unittest.main()

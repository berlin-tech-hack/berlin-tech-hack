import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from case_store import CaseStore
from access_data import reservation_entry_guides
from operations import Operations

class FakeRepository:
    r={'resourceId':'rsv-1','externalId':'123','channelReservationId':'ABC','unitResourceId':'unt-1','isCurrent':True,'lifecycleState':'checked_in','arrivalDate':'2026-11-27','departureDate':'2026-11-30','listingName':'Test studio','guest':{'firstName':'A','lastName':'Müller','phone':'private','email':'guest@example.test'},'pricing':{'extras':[{'name':'Garage space','amount':30}]}}
    u={
        'resourceId':'unt-1','pmsId':'1.2.3.4','parent':'1.2.3',
        'profile':{'name':'Test studio','wifiDetails':{'ssid':'demo-net','password':'secret','routerLocation':'TV shelf'}},
        'accessInfo':{'checkInSteps':[
            {'order':3,'name':'Apartment door','accessMethods':[{'type':'pin_code','instructions':'Enter the personal code.'}],
             'lock':{'classification':'primary','smartLockResourceId':'lock-1'}},
            {'order':4,'name':'Backup key','accessMethods':[{'type':'key_box','instructions':'Use the reviewed backup box.'}],
             'lock':{'classification':'backup'}},
        ]},
    }
    p={'1.2.3':{'resourceId':'bld-1','parent':'1.2','layer':'building'},'1.2':{'resourceId':'prp-1','parent':'1','layer':'property'},'1':{'resourceId':'cty-1','layer':'city','city':'Berlin'}}
    def find_booking(self,ref): return [self.r] if ref in ('123','ABC','rsv-1') else []
    def booking(self,rid): return self.r if rid=='rsv-1' else None
    def unit(self,uid): return self.u if uid=='unt-1' else None
    def parent(self,pms): return self.p.get(pms)
    def knowledge(self):
        def article(id,scope,mode='include',revision=1,title='wifi heating'):
            return {'resourceId':id,'status':'published','aiEligible':True,'latestRevision':{'revision':revision,'title':title,'bodyMarkdown':'SECRET RAW'},'links':[{'resourceId':scope,'linkMode':mode}]}
        return [article('kne-354d3eb61abf','prp-1'),article('kne-4ce8284acf81','unt-other'),article('kne-940f5a5a1162','cty-1',revision=99),article('kne-c8bca49063ac','prp-1','exclude'),article('kne-68cf4ec7d881','unt-1',title='Kanalblick: garage')]
    def access_codes(self,reservation_id):
        return [{'resourceId':'code-1','reservationResourceId':reservation_id,'smartLockResourceId':'lock-1','code':'246810',
                 'validFrom':'2026-11-27T15:00:00+01:00','validUntil':'2026-11-30T11:00:00+01:00','status':'active'}]
    def entry_guide(self,reservation_id):
        return {'reservationResourceId':reservation_id,'lines':['Address: Demo Street 1','Your personal code for all doors: 246810','1. Enter the building.']}
    def lock_devices(self,device_ids):
        return [{'resourceId':'lock-1','name':'Test studio lock','deviceKind':'lock','status':'online','batteryLevel':42,
                 'lockState':'locked','lastSeenAt':'2026-11-28T09:58:00+01:00'}] if 'lock-1' in device_ids else []
    def backup_access(self,unit_id):
        if unit_id!='unt-1': return None
        return {'article_id':'kne-backup','revision':1,'code':'1357','location':'Bike room key box.',
                'instructions':'Use only after the keypad fails.'}

class Tests(unittest.TestCase):
    def setUp(self): self.ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00')
    def test_isolation_and_verification(self):
        self.assertFalse(self.ops.reservation('one')['ok'])
        self.assertFalse(self.ops.verify('one','123','wrong')['ok'])
        self.assertTrue(self.ops.verify('one','123','Mueller'.replace('ue','ü'))['ok'])
        self.assertFalse(self.ops.apartment('two')['ok'])
        self.assertFalse(self.ops.verify('one','ABC','Müller')['ok'])
    def test_safe_fields_and_scope(self):
        self.ops.verify('one','ABC','Müller')
        data=self.ops.apartment('one'); self.assertEqual(data['wifi']['ssid'],'demo-net'); self.assertEqual(data['city'],'Berlin')
        self.assertNotIn('secret',str(data)); self.assertNotIn('private',str(self.ops.reservation('one')))
        hits=self.ops.search('one','wifi heating')['matches']; self.assertEqual([x['article_id'] for x in hits],['kne-354d3eb61abf']); self.assertNotIn('SECRET RAW',str(hits))
        parking=self.ops.search('one','parking garage')['matches']; self.assertEqual(parking[0]['article_id'],'kne-68cf4ec7d881')
        self.assertIn('includes a paid garage-space extra',parking[0]['guidance'])
        original=FakeRepository.r['pricing']; FakeRepository.r['pricing']={'extras':[]}
        try:
            unbooked=self.ops.search('one','parking garage')['matches'][0]['guidance']
            self.assertIn('does not show a parking-space extra',unbooked)
            self.assertNotIn('remote',unbooked.casefold()); self.assertNotIn('space 17',unbooked.casefold())
        finally:
            FakeRepository.r['pricing']=original
    def test_credentials_and_lock_snapshot_require_verification(self):
        self.assertEqual(self.ops.wifi_credentials('one').get('code'),'verification_required')
        self.assertEqual(self.ops.guest_access_instructions('one').get('code'),'verification_required')
        self.assertEqual(self.ops.lock_status('one').get('code'),'verification_required')
        self.assertTrue(self.ops.verify('one','ABC','Müller')['ok'])
        wifi=self.ops.wifi_credentials('one')
        self.assertEqual(wifi['network'],'demo-net'); self.assertEqual(wifi['password'],'secret')
        access=self.ops.guest_access_instructions('one')
        self.assertEqual(access['credentials'][0]['code'],'246810')
        self.assertFalse(any('personal code' in line for line in access['guide']))
        status=self.ops.lock_status('one')
        self.assertFalse(status['is_live']); self.assertEqual(status['devices'][0]['batteryLevel'],42)
    def test_attempt_limit(self):
        for _ in range(5): self.assertFalse(self.ops.verify('one','123','wrong')['ok'])
        self.assertFalse(self.ops.verify('one','123','Müller')['ok'])
    def test_partial_reference_does_not_consume_attempts(self):
        for _ in range(10):
            result=self.ops.verify('one','12','Müller')
            self.assertEqual(result.get('code'),'incomplete_reference')
        for _ in range(4): self.assertFalse(self.ops.verify('one','123','wrong')['ok'])
        self.assertTrue(self.ops.verify('one','123','Müller')['ok'])
    def test_snapshot_date(self):
        ops=Operations(FakeRepository(),'2026-12-01'); self.assertFalse(ops.verify('one','123','Müller')['ok'])
    def test_entry_guide_extraction_keeps_access_and_omits_wifi(self):
        guides=reservation_entry_guides([{
            'reservationResourceId':'rsv-1',
            'messages':[{'id':'msg-1','createdAt':'2026-11-27T10:00:00+01:00','status':'sent','isIncoming':False,
                         'body':'Hello\nAddress: Demo Street 1\nKey box in lobby, code 1357.\nWifi: demo-net / secret\nInternal note: private'}],
        }])
        self.assertEqual(guides[0]['lines'],['Address: Demo Street 1','Key box in lobby, code 1357.'])
        self.assertNotIn('secret',str(guides))

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=CaseStore(Path(self.temp.name)/'cases.sqlite3')
        self.ops=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',self.store)
        self.assertTrue(self.ops.verify('call-one','ABC','Müller')['ok'])

    def progress_to_retest(self,case_id):
        steps=(
            ('confirm_scope','all_devices'),
            ('confirm_ssid','correct_ssid'),
            ('power_cycle_router','completed'),
        )
        for step,outcome in steps:
            result=self.ops.record_case_step('call-one',case_id,step,outcome,'caller confirmed')
            self.assertTrue(result['ok'],result)

    def test_answered_question_is_done_and_unknown_question_is_handed_over(self):
        answered=self.ops.record_answered_question('call-one')
        self.assertEqual(answered['case']['status'],'open')
        self.store.resolve_case(answered['case']['id'],'Guest question answered during the call.')
        resolved_day=datetime.fromisoformat(self.store.get_case(answered['case']['id'])['resolved_at']).date().isoformat()
        self.assertTrue(any(item['id']==answered['case']['id'] for item in self.ops.handled_today(resolved_day)['items']))

        handoff=self.ops.handoff_question('call-one')
        self.assertEqual(handoff['case']['status'],'escalated')
        self.assertEqual((handoff['ticket']['team'],handoff['ticket']['priority']),('guest_communication','normal'))
        self.assertTrue(any(case['id']==handoff['case']['id'] and case['holder']=='person' for case in self.ops.staff_cases()['cases']))
        # The ticket was opened without the request; naming it afterwards must reach the card, on one line.
        named=self.ops.handoff_question('call-one','Money back for a day\nwithout hot water.')
        self.assertEqual((named['created'],named['ticket']['title']),(False,'Money back for a day without hot water'))
        self.assertTrue(any(case['title']=='Money back for a day without hot water' for case in self.ops.staff_cases()['cases']))

    def test_resolved_wifi_journey(self):
        started=self.ops.start_case('call-one','wifi')
        self.assertTrue(started['ok']); self.assertTrue(started['created'])
        self.assertEqual(started['next_step']['id'],'confirm_scope')
        case_id=started['case']['id']
        premature=self.ops.resolve_support_case('call-one',case_id,'Guest says it might be fixed.')
        self.assertEqual(premature.get('code'),'successful_outcome_required')
        self.progress_to_retest(case_id)
        final=self.ops.record_case_step('call-one',case_id,'retest_connection','resolved','webpage loaded')
        self.assertTrue(final['ok']); self.assertIsNone(final['next_step'])
        resolved=self.ops.resolve_support_case('call-one',case_id,'Connection worked after restarting the router.')
        self.assertTrue(resolved['changed']); self.assertEqual(resolved['case']['status'],'resolved')
        repeated=self.ops.resolve_support_case('call-one',case_id,'Connection worked after restarting the router.')
        self.assertTrue(repeated['ok']); self.assertFalse(repeated['changed'])
        status=self.ops.case_status('call-one',case_id)
        self.assertIsNone(status['ticket']); self.assertEqual(status['guest_updates'],[])
        resolved_day=datetime.fromisoformat(self.store.get_case(case_id)['resolved_at']).date().isoformat()
        handled=self.ops.handled_today(resolved_day)
        item=next(item for item in handled['items'] if item['id']==case_id)
        self.assertEqual((item['flat'],item['case']['status'],item['case']['title']),('Test studio','resolved','Wi-Fi connectivity: completed'))
        self.assertTrue(any(event['kind']=='auto' and 'Solved on the call' in event['text'] for event in item['case']['history']))

    def test_staff_board_shows_open_then_escalated_case_with_history(self):
        case_id=self.ops.start_case('call-one','wifi')['case']['id']
        live=self.ops.staff_cases()['cases']
        self.assertEqual([(c['id'],c['status'],c['holder'],c['due']) for c in live],[(case_id,'open','ai','live call')])
        self.assertIsNone(live[0]['ticket']); self.assertIsNone(live[0]['owner'])
        self.progress_to_retest(case_id)
        self.ops.record_case_step('call-one',case_id,'retest_connection','unresolved','still offline')
        self.ops.escalate_support_case('call-one',case_id,'Wi-Fi is still offline after the router restart.')
        board=self.ops.staff_case(case_id)['case']
        self.assertEqual((board['status'],board['holder'],board['urgency'],board['city']),('escalated','person','Medium','Berlin'))
        self.assertEqual(board['owner'],{'team':'maintenance','label':'Maintenance'})
        self.assertEqual(board['ticket']['status'],'open')
        self.assertEqual([step['outcome'] for step in board['troubleshooting']],['all devices','correct ssid','completed','unresolved'])
        self.assertIn('retest_connection = unresolved → escalate',board['rule'])
        self.assertIn('A',board['suggested_reply'])
        # The staff view must never carry credentials or guest contact details.
        for secret in ('secret','private','guest@example.test','246810'):
            self.assertNotIn(secret,str(board))
        self.assertEqual(self.ops.staff_case('case_missing').get('code'),'case_not_found')

    def test_staff_takes_then_resolves_a_ticket(self):
        case_id=self.ops.start_case('call-one','wifi')['case']['id']
        self.progress_to_retest(case_id)
        self.ops.record_case_step('call-one',case_id,'retest_connection','unresolved','')
        self.ops.escalate_support_case('call-one',case_id,'Wi-Fi is still offline after the router restart.')
        taken=self.ops.advance_staff_case(case_id,'Jonas Albrecht')['case']
        self.assertEqual((taken['ticket']['status'],taken['action_label'],taken['owner']['label']),('in_progress','Mark resolved','Maintenance · Jonas Albrecht'))
        done=self.ops.advance_staff_case(case_id,'Jonas Albrecht')['case']
        self.assertEqual((done['status'],done['ticket']['status']),('resolved','resolved'))
        self.assertEqual(self.ops.staff_cases()['cases'],[])
        day=datetime.fromisoformat(self.store.get_case(case_id)['resolved_at']).date().isoformat()
        self.assertIn('ticket resolved by the team',self.ops.handled_today(day)['items'][0]['text'])

    def test_staff_board_flags_a_call_that_ended_without_an_outcome(self):
        from datetime import timedelta, timezone
        from zoneinfo import ZoneInfo
        from staff_view import board_case
        from playbooks import playbook
        case_id=self.ops.start_case('call-one','wifi')['case']['id']
        detail=self.store.detail(case_id)
        later=datetime.now(timezone.utc)+timedelta(minutes=30)
        board=board_case(detail,FakeRepository.r,'Test studio','Berlin',playbook('wifi'),ZoneInfo('Europe/Berlin'),now=later)
        self.assertEqual((board['status'],board['holder'],board['owner']['team']),('call_dropped','person','guest_communication'))

    def test_resolved_case_leaves_the_staff_board(self):
        case_id=self.ops.start_case('call-one','wifi')['case']['id']
        self.progress_to_retest(case_id)
        self.ops.record_case_step('call-one',case_id,'retest_connection','resolved','webpage loaded')
        self.ops.resolve_support_case('call-one',case_id,'Connection worked after restarting the router.')
        self.assertEqual(self.ops.staff_cases()['cases'],[])

    def test_sensitive_reads_are_audited_and_backup_is_playbook_gated(self):
        self.ops.wifi_credentials('call-one')
        self.ops.guest_access_instructions('call-one')
        self.ops.lock_status('call-one')
        case_id=self.ops.start_case('call-one','access')['case']['id']
        early=self.ops.backup_key('call-one',case_id)
        self.assertEqual(early.get('code'),'backup_not_authorized')
        steps=(
            ('access_safety_check','safe'),
            ('access_identify_problem','keypad_unresponsive'),
            ('access_safe_retry','lock_unresponsive'),
            ('access_retest','unresolved'),
        )
        for step,outcome in steps:
            self.assertTrue(self.ops.record_case_step('call-one',case_id,step,outcome,'caller confirmed')['ok'])
        backup=self.ops.backup_key('call-one',case_id)
        self.assertTrue(backup['available']); self.assertEqual(backup['code'],'1357')
        actions=[event['action'] for event in self.store.security_events('rsv-1')]
        self.assertEqual(actions,['wifi_credentials_released','primary_access_released','lock_status_read','backup_access_requested'])

    def test_escalation_and_consent_gated_outbox_are_idempotent(self):
        case_id=self.ops.start_case('call-one','internet')['case']['id']
        premature=self.ops.escalate_support_case('call-one',case_id,'Wi-Fi is not currently working.')
        self.assertEqual(premature.get('code'),'unresolved_workflow_required')
        self.progress_to_retest(case_id)
        self.assertTrue(self.ops.record_case_step('call-one',case_id,'retest_connection','unresolved','still offline')['ok'])
        first=self.ops.escalate_support_case('call-one',case_id,'Wi-Fi remains unavailable after the safe steps.')
        second=self.ops.escalate_support_case('call-one',case_id,'Wi-Fi remains unavailable after the safe steps.')
        self.assertTrue(first['created']); self.assertFalse(second['created'])
        self.assertEqual(first['ticket']['id'],second['ticket']['id'])
        denied=self.ops.queue_guest_update('call-one',case_id,'ticket_created',False)
        self.assertEqual(denied.get('code'),'consent_required')
        queued=self.ops.queue_guest_update('call-one',case_id,'ticket_created',True)
        repeated=self.ops.queue_guest_update('call-one',case_id,'ticket_created',True)
        self.assertTrue(queued['created']); self.assertFalse(repeated['created'])
        self.assertEqual(queued['update']['recipient'],'g***@example.test')
        status=self.ops.case_status('call-one',case_id)
        self.assertEqual(status['ticket']['team'],'maintenance')
        self.assertEqual(status['ticket']['status'],'open')
        self.assertNotIn('guest@example.test',str(status))
        resumed=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',CaseStore(Path(self.temp.name)/'cases.sqlite3'))
        self.assertTrue(resumed.verify('call-two','ABC','Müller')['ok'])
        existing=resumed.start_case('call-two','wifi')
        self.assertFalse(existing['created']); self.assertEqual(existing['case']['id'],case_id)

    def test_enforces_order_ownership_and_exact_retry(self):
        unverified=Operations(FakeRepository(),'2026-11-28T10:00:00+01:00',self.store)
        self.assertEqual(unverified.start_case('other','wifi').get('code'),'verification_required')
        case_id=self.ops.start_case('call-one','wifi')['case']['id']
        wrong=self.ops.record_case_step('call-one',case_id,'confirm_ssid','correct_ssid','')
        self.assertEqual(wrong.get('code'),'step_out_of_order')
        invalid=self.ops.record_case_step('call-one',case_id,'confirm_scope','fixed','')
        self.assertEqual(invalid.get('code'),'invalid_outcome')
        first=self.ops.record_case_step('call-one',case_id,'confirm_scope','one_device','phone only')
        replay=self.ops.record_case_step('call-one',case_id,'confirm_scope','one_device','phone only')
        self.assertTrue(first['ok']); self.assertTrue(replay['ok']); self.assertTrue(replay['replayed'])
        conflict=self.ops.record_case_step('call-one',case_id,'confirm_scope','all_devices','different')
        self.assertEqual(conflict.get('code'),'step_out_of_order')

    def test_all_remaining_playbooks_route_unresolved_cases(self):
        paths=(
            ('heating',(
                ('heating_safety_check','no_hazard'),
                ('heating_confirm_scope','both'),
                ('heating_check_controls','controls_already_on'),
                ('heating_retest','unresolved'),
            ),'maintenance','high'),
            ('access',(
                ('access_safety_check','safe'),
                ('access_identify_problem','locked_outside'),
                ('access_safe_retry','retry_completed'),
                ('access_retest','unresolved'),
                ('access_backup','backup_unavailable'),
            ),'local_operations','urgent'),
            ('cleaning',(
                ('cleaning_identify_problem','bathroom_or_kitchen'),
                ('cleaning_assess_impact','minor_but_usable'),
                ('cleaning_choose_resolution','needs_reclean'),
            ),'cleaning','normal'),
            ('broken_item',(
                ('item_classify','bedding_or_amenity'),
                ('item_safety_check','safe_and_intact'),
                ('item_safe_retry','not_applicable'),
            ),'cleaning','normal'),
            ('noise',(
                ('noise_safety_check','no_immediate_danger'),
                ('noise_identify_source','another_apartment'),
                ('noise_current_status','ongoing'),
            ),'local_operations','high'),
        )
        for issue,steps,team,priority in paths:
            with self.subTest(issue=issue):
                started=self.ops.start_case('call-one',issue)
                self.assertTrue(started['ok'],started)
                case_id=started['case']['id']
                for step,outcome in steps:
                    result=self.ops.record_case_step('call-one',case_id,step,outcome,'caller confirmed')
                    self.assertTrue(result['ok'],result)
                self.assertIsNone(result['next_step'])
                escalated=self.ops.escalate_support_case('call-one',case_id,f'{issue} remains unresolved after reviewed steps.')
                self.assertTrue(escalated['ok'],escalated)
                self.assertEqual(escalated['ticket']['team'],team)
                self.assertEqual(escalated['ticket']['priority'],priority)

    def test_hazard_stops_troubleshooting_and_creates_urgent_ticket(self):
        started=self.ops.start_case('call-one','hot water')
        case_id=started['case']['id']
        hazard=self.ops.record_case_step('call-one',case_id,'heating_safety_check','gas_or_co_alarm','guest reports gas smell')
        self.assertTrue(hazard['ok']); self.assertIsNone(hazard['next_step'])
        self.assertIn('emergency services',hazard['guest_instruction'])
        self.assertIn('immediately',hazard['recommended_action'])
        ticket=self.ops.escalate_support_case('call-one',case_id,'Guest reports a gas smell and was told to leave safely.')
        self.assertEqual(ticket['ticket']['team'],'maintenance')
        self.assertEqual(ticket['ticket']['priority'],'urgent')

    def test_non_wifi_case_can_resolve_without_ticket(self):
        case_id=self.ops.start_case('call-one','noise complaint')['case']['id']
        steps=(
            ('noise_safety_check','no_immediate_danger'),
            ('noise_identify_source','street'),
            ('noise_current_status','resolved'),
        )
        for step,outcome in steps:
            result=self.ops.record_case_step('call-one',case_id,step,outcome,'caller confirmed')
            self.assertTrue(result['ok'],result)
        resolved=self.ops.resolve_support_case('call-one',case_id,'The noise stopped during the call.')
        self.assertTrue(resolved['ok']); self.assertEqual(resolved['case']['status'],'resolved')
        self.assertIsNone(self.ops.case_status('call-one',case_id)['ticket'])

if __name__=='__main__': unittest.main()

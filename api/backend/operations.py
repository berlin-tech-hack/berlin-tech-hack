"""Guest-scoped read-only tools. Mock verification is NOT production authentication."""
import re
import time
import unicodedata
from datetime import date
from case_store import CaseStoreError
from playbooks import escalation_policy, outcome_policy, playbook as get_playbook, render_step

# Explicitly reviewed guest-safe summaries of specific source revisions. No raw
# knowledge articles, access codes, staff contacts, or future scenarios returned.
REVIEWED = {
 'kne-940f5a5a1162':(1,'Berlin shops Sundays holidays pharmacy supermarket','Most shops close on Sundays and public holidays; some station supermarkets and small corner shops remain open. Check opening hours.'),
 'kne-dc7cbd8025df':(1,'Vienna Wien shops Sonntag holidays pharmacy supermarket','Many supermarkets close on Sundays; some at major train stations remain open. Check opening hours.'),
 'kne-c8bca49063ac':(1,'Lindenhof quiet hours noise trash pets luggage house rules','Quiet hours are 22:00 to 06:00 and Sundays. No pets or luggage storage in the building.'),
 'kne-354d3eb61abf':(1,'heating hot water radiator boiler kalt Heizung','The front building has shared central heating and hot water; the back building has individual boilers. Hot water in the front building may take around a minute. Escalate unresolved problems; do not advise gas repairs.'),
 'kne-4ce8284acf81':(1,'wifi wi-fi wlan internet router connection network','For the Vodafone Station, unplug the power cable, wait 30 seconds, reconnect, then allow about five minutes. Confirm equipment and safe access before advising this step.'),
 'kne-bd0f087c097f':(1,'quiet hours noise lift elevator house rules Hofgarten','Quiet hours are 22:00 to 06:00, and all day on Sundays and public holidays. The lift is for at most three people.'),
}

def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(value or '').casefold()) if not unicodedata.combining(c) and c.isalnum())

def err(msg, code=None, **details):
    result={'ok':False,'error':msg}
    if code: result['code']=code
    result.update(details)
    return result

class Operations:
    def __init__(self, repo, snapshot_date, case_store=None):
        self.repo=repo; self.snapshot_date=date.fromisoformat(snapshot_date[:10]); self.case_store=case_store; self.sessions={}; self.attempts={}
    def verify(self, call_id, booking_reference, last_name):
        if call_id in self.sessions and self.sessions[call_id][1]>time.monotonic():
            return err('Already verified for this call; cannot switch reservations.')
        now=time.monotonic()
        for key, (_,expiry) in list(self.sessions.items()):
            if expiry<=now: self.sessions.pop(key,None)
        for key, (_,expiry) in list(self.attempts.items()):
            if expiry<=now: self.attempts.pop(key,None)
        ref=''.join(booking_reference.split())
        if not ref or len(ref)>100 or not norm(last_name) or len(last_name)>100: return err('Verification failed.')
        candidates=self.repo.find_booking(ref)
        # Numeric demo references contain eight digits. Short fragments are a
        # normal voice-input condition, not an authentication attempt.
        if not candidates and ref.isdigit() and len(ref)<8:
            return err('Booking reference is incomplete. Ask the caller to say all eight digits, read them back, and wait for confirmation before retrying.',
                       code='incomplete_reference')
        count, expiry=self.attempts.get(call_id,(0,now+1800))
        if count>=5: return err('Verification limit reached; human assistance needed.',code='attempt_limit')
        self.attempts[call_id]=(count+1,expiry)
        matches=[r for r in candidates if norm(r.get('guest',{}).get('lastName'))==norm(last_name) and r.get('isCurrent') is True]
        # Mock verification additionally restricts access to current stays.
        matches=[r for r in matches if r.get('lifecycleState') not in ('completed','cancelled','canceled') and date.fromisoformat(r['arrivalDate'])<=self.snapshot_date<=date.fromisoformat(r['departureDate'])]
        if len(matches)!=1:
            return err('Verification failed. Do not guess or try surname variants. Ask the caller to spell the exact surname and confirm the complete reference before making one new attempt.',
                       code='details_mismatch',attempts_remaining=4-count)
        r=matches[0]; self.sessions[call_id]=(r['resourceId'],now+1800)
        return {'ok':True,'verified':True,'verification_level':'mock_booking_match','first_name':r.get('guest',{}).get('firstName')}
    def _booking(self,call_id):
        rid,expiry=self.sessions.get(call_id,('',0))
        return self.repo.booking(rid) if expiry>time.monotonic() else None
    def reservation(self, call_id):
        r=self._booking(call_id)
        if not r: return err('Verify the guest first.')
        return {'ok':True,'booking':{k:r.get(k) for k in ('listingName','arrivalDate','departureDate','checkInTime','checkOutTime','lifecycleState')}}
    def _hierarchy(self,r):
        unit=self.repo.unit(r['unitResourceId']); chain=[]; seen=set()
        node=unit
        while node and node['resourceId'] not in seen and len(chain)<8:
            chain.append(node); seen.add(node['resourceId']); node=self.repo.parent(node['parent']) if node.get('parent') else None
        return chain
    def apartment(self,call_id):
        r=self._booking(call_id)
        if not r: return err('Verify the guest first.')
        chain=self._hierarchy(r)
        if not chain: return err('Apartment data unavailable.')
        profile=chain[0].get('profile') or {}; wifi=profile.get('wifiDetails') or {}
        return {'ok':True,'name':profile.get('name'),'city':next((x.get('city') for x in chain if x.get('layer')=='city'),None),
                'wifi':{'ssid':wifi.get('ssid'),'router_location':wifi.get('routerLocation')},
                'snapshot_date':str(self.snapshot_date),'note':'Wi-Fi password, entry codes and raw operational notes intentionally withheld in demo.'}
    def search(self,call_id,query):
        r=self._booking(call_id)
        if not r: return err('Verify the guest first.')
        scope={x['resourceId'] for x in self._hierarchy(r)}
        terms=set(re.findall(r'\w+',query.casefold()[:300]))-{'the','a','to','is','not','my','how','in','can','i','and','with','what','working'}
        hits=[]
        for article in self.repo.knowledge():
            aid=article['resourceId']; reviewed=REVIEWED.get(aid); rev=article.get('latestRevision') or {}
            if not reviewed or article.get('status')!='published' or article.get('aiEligible') is not True or rev.get('revision')!=reviewed[0]: continue
            links=article.get('links') or []
            if any(l.get('linkMode')=='exclude' and l.get('resourceId') in scope for l in links): continue
            if not any(l.get('linkMode')=='include' and l.get('resourceId') in scope for l in links): continue
            words=set(re.findall(r'\w+',reviewed[1].casefold()+' '+str(rev.get('title','')).casefold()))
            score=len(terms&words)
            if score: hits.append((score,{'article_id':aid,'title':rev.get('title'),'revision':reviewed[0],'guidance':reviewed[2],'review_status':'demo summary; validate with Arbio'}))
        hits.sort(key=lambda x:(-x[0],x[1]['article_id']))
        return {'ok':True,'matches':[hit[1] for hit in hits[:3]],'note':'If no matching reviewed guidance, ask clarifying questions or refer to human support. Do not invent actions.'}

    def _workflow_ready(self):
        return self.case_store is not None

    @staticmethod
    def _public_case(case):
        return {key:case.get(key) for key in ('id','issue_type','status','current_step','created_at','updated_at')}

    @staticmethod
    def _masked_email(value):
        local, separator, domain=str(value or '').partition('@')
        if not separator or not local or not domain: return None
        return local[:1]+'***@'+domain

    def _owned_case(self,call_id,case_id):
        booking=self._booking(call_id)
        if not booking: return None,None,err('Verify the guest first.',code='verification_required')
        if not self._workflow_ready(): return None,None,err('Case workflow is unavailable.',code='workflow_unavailable')
        case=self.case_store.get_case(str(case_id or '').strip())
        if not case or case['reservation_id']!=booking['resourceId']:
            return None,None,err('Support case not found for this reservation.',code='case_not_found')
        return booking,case,None

    def start_case(self,call_id,issue_type):
        booking=self._booking(call_id)
        if not booking: return err('Verify the guest first.',code='verification_required')
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        book=get_playbook(issue_type)
        if not book: return err('Supported issues are Wi-Fi, heating or hot water, access, cleaning, missing or broken items, and noise.',code='unsupported_issue')
        chain=self._hierarchy(booking)
        if not chain: return err('Apartment data unavailable.',code='apartment_unavailable')
        profile=chain[0].get('profile') or {}; wifi=profile.get('wifiDetails') or {}
        case,created=self.case_store.create_case(booking['resourceId'],booking['unitResourceId'],book,call_id)
        context={'ssid':wifi.get('ssid'),'router_location':wifi.get('routerLocation')}
        next_step=render_step(book,case['current_step'],context) if case['status']=='open' else None
        if case['status']=='escalated':
            note='This case is already escalated. Call get_case_status and do not repeat troubleshooting or create another ticket.'
        elif next_step:
            note='Follow this one step and record the caller’s actual outcome; never invent or skip outcomes.'
        else:
            note='All workflow steps are recorded. Call get_case_status before resolving or escalating from the recorded outcome.'
        return {
            'ok':True,
            'created':created,
            'case':self._public_case(case),
            'playbook':{'id':book['id'],'version':book['version'],'title':book['title'],'goal':book['goal']},
            'next_step':next_step,
            'note':note,
        }

    def record_case_step(self,call_id,case_id,step_id,outcome,notes=''):
        booking,case,failure=self._owned_case(call_id,case_id)
        if failure: return failure
        if case['status']!='open': return err('This support case is no longer open.',code='case_not_open')
        book=get_playbook(case['issue_type']); index=case['current_step']
        requested_id=str(step_id or '').strip()
        requested_index=next((position for position,step in enumerate(book['steps']) if step['id']==requested_id),None)
        expected=render_step(book,index,{})
        if requested_index is None or requested_index>index:
            return err('Record only the current playbook step.',code='step_out_of_order',expected_step=expected['id'] if expected else None)
        current=render_step(book,requested_index,{})
        normalized=str(outcome or '').strip().casefold()
        if normalized not in current['allowed_outcomes']:
            return err('Outcome is not allowed for this playbook step.',code='invalid_outcome',allowed_outcomes=current['allowed_outcomes'])
        clean_notes=' '.join(str(notes or '').split())[:300]
        policy=outcome_policy(book,current['id'],normalized)
        next_index=requested_index+1
        if policy['action']:
            next_index=len(book['steps'])
        try:
            updated,replayed=self.case_store.record_step(case['id'],requested_index,next_index,current['id'],normalized,clean_notes)
        except CaseStoreError as exc:
            return err(str(exc),code=exc.code)
        chain=self._hierarchy(booking); profile=(chain[0].get('profile') or {}) if chain else {}; wifi=profile.get('wifiDetails') or {}
        next_step=render_step(book,updated['current_step'],{'ssid':wifi.get('ssid'),'router_location':wifi.get('routerLocation')})
        recommended=None
        if replayed and policy['action']=='resolve': recommended='This resolved outcome was already recorded. Call resolve_case without repeating the step.'
        elif replayed and policy['action']=='emergency': recommended='This safety outcome was already recorded. Read the guest_instruction immediately, then call escalate_case once.'
        elif replayed and policy['action']=='escalate': recommended='This unresolved outcome was already recorded. Call escalate_case once without repeating the step.'
        elif replayed: recommended='This outcome was already recorded. Continue with the returned next step without repeating it.'
        elif policy['action']=='resolve': recommended='Call resolve_case with a concise description of what worked.'
        elif policy['action']=='emergency': recommended='Read the guest_instruction immediately, then call escalate_case once. Never claim Arbio contacted emergency services.'
        elif policy['action']=='escalate': recommended='Call escalate_case once with a concise factual summary.'
        return {'ok':True,'replayed':replayed,'case':self._public_case(updated),'recorded':{'step_id':current['id'],'outcome':normalized},
                'next_step':next_step,'recommended_action':recommended,'guest_instruction':policy['guest_instruction']}

    def resolve_support_case(self,call_id,case_id,resolution):
        _,case,failure=self._owned_case(call_id,case_id)
        if failure: return failure
        clean=' '.join(str(resolution or '').split())[:500]
        if len(clean)<5: return err('Provide a concise resolution describing what worked.',code='resolution_required')
        if case['status']!='resolved':
            detail=self.case_store.detail(case['id'])
            events=[event for event in detail['events'] if event['event_type']=='playbook_step']
            terminal=events[-1] if events else None
            book=get_playbook(case['issue_type'])
            policy=outcome_policy(book,terminal['step_id'],terminal['payload'].get('outcome')) if terminal else {'action':None}
            if policy['action']!='resolve':
                return err('Record a guest-confirmed resolved outcome before resolving the case.',code='successful_outcome_required')
        try:
            updated,changed=self.case_store.resolve_case(case['id'],clean)
        except CaseStoreError as exc:
            return err(str(exc),code=exc.code)
        return {'ok':True,'changed':changed,'case':self._public_case(updated),'message':'Case resolved. Do not create a ticket.'}

    def escalate_support_case(self,call_id,case_id,summary):
        booking,case,failure=self._owned_case(call_id,case_id)
        if failure: return failure
        clean=' '.join(str(summary or '').split())[:500]
        if len(clean)<10: return err('Provide a concise factual escalation summary.',code='summary_required')
        book=get_playbook(case['issue_type']); detail=self.case_store.detail(case['id'])
        attempted=[]
        terminal_event=None
        for event in detail['events']:
            if event['event_type']=='playbook_step':
                terminal_event=event
                attempted.append(f"{event['step_id']}={event['payload'].get('outcome')}")
        terminal_policy=(outcome_policy(book,terminal_event['step_id'],terminal_event['payload'].get('outcome'))
                         if terminal_event else {'action':None})
        if not detail['ticket'] and terminal_policy['action'] not in ('escalate','emergency'):
            return err('Complete the reviewed workflow and record that the problem remains unresolved before escalation.',code='unresolved_workflow_required')
        title=f"{book['title']} support needed — {booking.get('listingName') or 'verified apartment'}"
        description=(f"Verified reservation {booking['resourceId']}. Safe steps attempted: "
                     f"{', '.join(attempted) if attempted else 'none recorded'}. Guest-facing summary: {clean}")
        escalation=escalation_policy(book,detail['events'])
        try:
            ticket,created=self.case_store.escalate_case(case['id'],escalation['team'],escalation['priority'],title,description,clean)
        except CaseStoreError as exc:
            return err(str(exc),code=exc.code)
        return {'ok':True,'created':created,'case_id':case['id'],
                'ticket':{key:ticket[key] for key in ('id','team','priority','status','title')},
                'message':f"A {ticket['team']} ticket is open. Offer to queue an email confirmation; do not claim it was sent."}

    def queue_guest_update(self,call_id,case_id,update_type,consent_confirmed):
        booking,case,failure=self._owned_case(call_id,case_id)
        if failure: return failure
        if consent_confirmed is not True:
            return err('Ask the guest for explicit email consent before queuing an update.',code='consent_required')
        if str(update_type or '').strip()!='ticket_created':
            return err('Only the ticket_created email template is approved.',code='unsupported_update')
        email=(booking.get('guest') or {}).get('email','').strip()
        if '@' not in email: return err('No valid email is stored for this reservation.',code='email_unavailable')
        detail=self.case_store.detail(case['id']); ticket=detail['ticket'] if detail else None
        if not ticket: return err('Create the ticket before queuing its confirmation.',code='ticket_required')
        subject='Arbio support case update'
        book=get_playbook(case['issue_type'])
        body=(f"We opened {ticket['team']} ticket {ticket['id']} for the {book['title'].lower()} issue at "
              f"{booking.get('listingName') or 'your apartment'}. Its current status is open. "
              "Arbio support will provide another update when the status changes.")
        try:
            update,created=self.case_store.queue_update(case['id'],'ticket_created',email,subject,body)
        except CaseStoreError as exc:
            return err(str(exc),code=exc.code)
        return {'ok':True,'created':created,'update':{'id':update['id'],'channel':update['channel'],
                'recipient':self._masked_email(update['recipient']),'status':update['status'],'subject':update['subject']},
                'message':'Email is queued in the demo outbox; it has not been delivered.'}

    def case_status(self,call_id,case_id):
        _,case,failure=self._owned_case(call_id,case_id)
        if failure: return failure
        detail=self.case_store.detail(case['id'])
        events=[]
        for event in detail['events']:
            details={} if event['event_type']=='case_started' else event['payload']
            events.append({'type':event['event_type'],'step_id':event['step_id'],'details':details,'created_at':event['created_at']})
        ticket=detail['ticket']
        public_ticket={key:ticket[key] for key in ('id','team','priority','status','title','created_at','updated_at')} if ticket else None
        updates=[{'id':item['id'],'type':item['update_type'],'channel':item['channel'],'recipient':self._masked_email(item['recipient']),
                  'status':item['status'],'created_at':item['created_at']} for item in detail['guest_updates']]
        return {'ok':True,'case':self._public_case(detail['case']),'events':events,'ticket':public_ticket,'guest_updates':updates}

"""Guest-scoped read-only tools. Mock verification is NOT production authentication."""
import re
import time
import unicodedata
from datetime import date, datetime, time as clock_time, timedelta, timezone
from zoneinfo import ZoneInfo
from case_store import CaseStoreError
from playbooks import escalation_policy, outcome_policy, playbook as get_playbook, render_step
from sms import send_sms
from staff_view import TEAM_LABELS, board_case, channel, issue_title

# Explicitly reviewed guest-safe summaries of specific source revisions. No raw
# knowledge articles, access codes, staff contacts, or future scenarios returned.
REVIEWED = {
 'kne-940f5a5a1162':(1,'Berlin shops Sundays holidays pharmacy supermarket','Most shops close on Sundays and public holidays; some station supermarkets and small corner shops remain open. Check opening hours.'),
 'kne-dc7cbd8025df':(1,'Vienna Wien shops Sonntag holidays pharmacy supermarket','Many supermarkets close on Sundays; some at major train stations remain open. Check opening hours.'),
 'kne-c8bca49063ac':(1,'Lindenhof quiet hours noise trash pets luggage house rules','Quiet hours are 22:00 to 06:00 and Sundays. No pets or luggage storage in the building.'),
 'kne-354d3eb61abf':(1,'heating hot water radiator boiler kalt Heizung','The front building has shared central heating and hot water; the back building has individual boilers. Hot water in the front building may take around a minute. Escalate unresolved problems; do not advise gas repairs.'),
 'kne-4ce8284acf81':(1,'wifi wi-fi wlan internet router connection network','For the Vodafone Station, unplug the power cable, wait 30 seconds, reconnect, then allow about five minutes. Confirm equipment and safe access before advising this step.'),
 'kne-68cf4ec7d881':(1,'parking car park garage parking space vehicle auto parkplatz stellplatz','The Kanalblick garage costs 15 EUR per night, has a 2.00 m height limit, and is only for guests who booked it.'),
 'kne-bd0f087c097f':(1,'quiet hours noise lift elevator house rules Hofgarten','Quiet hours are 22:00 to 06:00, and all day on Sundays and public holidays. The lift is for at most three people.'),
}

def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(value or '').casefold()) if not unicodedata.combining(c) and c.isalnum())

ANSWERED='Guest question answered during the call.'

def err(msg, code=None, **details):
    result={'ok':False,'error':msg}
    if code: result['code']=code
    result.update(details)
    return result

HANDOFF_TITLE='Answer the guest question'

class Operations:
    def __init__(self, repo, snapshot_date, case_store=None, sender=send_sms):
        self.repo=repo; self.sender=sender; self.texted=set()
        parsed=datetime.fromisoformat(snapshot_date)
        if parsed.tzinfo is None: parsed=parsed.replace(tzinfo=timezone.utc)
        self.snapshot_at=parsed
        self.snapshot_date=parsed.date()
        self.case_store=case_store; self.sessions={}; self.attempts={}; self.chats=set()
        # A resumed case was opened by an earlier call, so the store alone cannot say where this call's spoken turns go.
        self.call_cases={}
        # A successful read tool becomes a completed dashboard record only
        # after the assistant has actually spoken its answer; the value is its "Done today" line.
        self.pending_answers={}
        # Set by the server once the board exists: a known building-wide cause answers a guest before any playbook starts.
        self.incidents=None; self.incidents_told=set()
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
        case_id=self.call_cases.get(call_id)
        if case_id and self.case_store:
            self.case_store.bind_case(case_id,r['resourceId'],r['unitResourceId'])
        return {'ok':True,'verified':True,'verification_level':'mock_booking_match','first_name':r.get('guest',{}).get('firstName')}
    def stay_current(self,r):
        return (r.get('isCurrent') is True and r.get('lifecycleState') not in ('completed','cancelled','canceled')
                and date.fromisoformat(r['arrivalDate'])<=self.snapshot_date<=date.fromisoformat(r['departureDate']))
    def bind(self, call_id, reservation_id):
        """Bind a guest chat thread to its reservation without a booking-reference check.

        An Airbnb or Booking.com thread exists only between the platform's signed-in guest and
        this one booking, so the platform has already done what the phone call does by voice.
        """
        if call_id in self.sessions: return err('This thread is already bound to a reservation.',code='already_bound')
        r=self.repo.booking(str(reservation_id or '').strip()) if reservation_id else None
        if not r or not self.stay_current(r): return err('No current reservation with this id.',code='reservation_not_current')
        # A message thread lasts the whole stay, not one phone call.
        self.sessions[call_id]=(r['resourceId'],time.monotonic()+12*3600); self.chats.add(call_id)
        return {'ok':True,'first_name':r.get('guest',{}).get('firstName')}
    def bind_call(self, call_id, reservation_id):
        """Bind a voice call started from the guest's platform thread, where the platform already knows the guest.

        Unlike bind, the call stays out of self.chats, so its cases are tagged as calls, and it lasts as long as a verified call.
        """
        r=self.repo.booking(str(reservation_id or '').strip()) if reservation_id else None
        if not r or not self.stay_current(r): return err('No current reservation with this id.',code='reservation_not_current')
        self.sessions[call_id]=(r['resourceId'],time.monotonic()+1800)
        return {'ok':True,'first_name':r.get('guest',{}).get('firstName')}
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
                'snapshot_date':str(self.snapshot_date),'note':'Use the dedicated verified tools for Wi-Fi credentials and access instructions. Raw operational notes remain withheld.'}

    def _audit(self,call_id,booking,action,resource_id):
        if self.case_store:
            self.case_store.audit_access(call_id,booking['resourceId'],action,str(resource_id or booking['unitResourceId']))

    @staticmethod
    def _access_steps(chain, backup=False):
        steps=[]
        for node in reversed(chain):
            for step in (node.get('accessInfo') or {}).get('checkInSteps') or []:
                lock=step.get('lock') or {}
                is_backup=lock.get('classification')=='backup'
                if is_backup != backup: continue
                methods=[]
                for method in step.get('accessMethods') or []:
                    instruction=' '.join(str(method.get('instructions') or '').split())
                    if instruction:
                        methods.append({'type':method.get('type'),'instructions':instruction})
                if methods:
                    steps.append({'order':step.get('order',999),'name':step.get('name') or 'Access step','methods':methods})
        steps.sort(key=lambda item:(item['order'],item['name']))
        return steps

    @staticmethod
    def _device_ids(chain):
        result=[]
        for node in chain:
            for step in (node.get('accessInfo') or {}).get('checkInSteps') or []:
                device=(step.get('lock') or {}).get('smartLockResourceId')
                if device: result.append(device)
        return list(dict.fromkeys(result))

    def wifi_credentials(self,call_id):
        booking=self._booking(call_id)
        if not booking: return err('Verify the guest first.',code='verification_required')
        chain=self._hierarchy(booking)
        profile=(chain[0].get('profile') or {}) if chain else {}
        wifi=profile.get('wifiDetails') or {}
        if not wifi.get('ssid') or not wifi.get('password'):
            return err('Wi-Fi credentials are unavailable for this apartment.',code='wifi_credentials_unavailable')
        self._audit(call_id,booking,'wifi_credentials_released',booking['unitResourceId'])
        return {
            'ok':True,
            'network':wifi['ssid'],
            'password':wifi['password'],
            'router_location':wifi.get('routerLocation'),
            'scope':'verified_current_reservation',
            'message':'Read the network name and password exactly to the verified guest. Do not reuse them for another caller.',
        }

    def guest_access_instructions(self,call_id):
        booking=self._booking(call_id)
        if not booking: return err('Verify the guest first.',code='verification_required')
        chain=self._hierarchy(booking)
        if not chain: return err('Apartment data unavailable.',code='apartment_unavailable')
        records=[]
        for item in self.repo.access_codes(booking['resourceId']):
            status=str(item.get('status') or '').casefold()
            try:
                valid_from=datetime.fromisoformat(item['validFrom'])
                valid_until=datetime.fromisoformat(item['validUntil'])
            except (KeyError,TypeError,ValueError):
                continue
            # Scheduled codes may be re-shared on arrival day, but the response
            # makes their activation time explicit. Expired/cancelled codes are never returned.
            if status not in ('active','scheduled') or not (valid_from.date()<=self.snapshot_date<=valid_until.date()):
                continue
            records.append({
                'code':str(item.get('code') or ''),
                'status':status,
                'valid_from':item['validFrom'],
                'valid_until':item['validUntil'],
                'valid_now':valid_from<=self.snapshot_at<=valid_until,
            })
        credentials=[]
        for code in dict.fromkeys(record['code'] for record in records if record['code']):
            matching=[record for record in records if record['code']==code]
            credentials.append({
                'code':code,
                'status':'active' if any(item['valid_now'] for item in matching) else 'scheduled',
                'valid_from':min(item['valid_from'] for item in matching),
                'valid_until':max(item['valid_until'] for item in matching),
            })
        guide=self.repo.entry_guide(booking['resourceId']) or {}
        guide_lines=[str(line) for line in guide.get('lines') or []]
        if credentials:
            guide_lines=[line for line in guide_lines if not line.startswith('Your personal code for all doors:')]
        steps=self._access_steps(chain,backup=False)
        if not credentials and not guide_lines and not steps:
            return err('Guest access instructions are unavailable.',code='access_instructions_unavailable')
        self._audit(call_id,booking,'primary_access_released',booking['unitResourceId'])
        return {
            'ok':True,
            'credentials':credentials,
            'guide':guide_lines,
            'steps':steps,
            'snapshot_at':self.snapshot_at.isoformat(),
            'scope':'verified_current_reservation',
            'message':'Read only the relevant instruction and exact credential. A scheduled code does not work before valid_from.',
        }

    def lock_status(self,call_id):
        booking=self._booking(call_id)
        if not booking: return err('Verify the guest first.',code='verification_required')
        chain=self._hierarchy(booking)
        device_ids=self._device_ids(chain)
        devices=[]
        for item in self.repo.lock_devices(device_ids):
            devices.append({key:item.get(key) for key in ('name','deviceKind','status','batteryLevel','lockState','lastSeenAt')})
        self._audit(call_id,booking,'lock_status_read',booking['unitResourceId'])
        return {
            'ok':True,
            'devices':devices,
            'snapshot_at':self.snapshot_at.isoformat(),
            'is_live':False,
            'message':'This is the imported snapshot, not a live device reading. State the timestamp when describing it.',
        }

    def backup_key(self,call_id,case_id):
        booking,case,failure=self._owned_case(call_id,case_id)
        if failure: return failure
        if case['issue_type']!='access' or case['status']!='open':
            return err('A currently open access case is required.',code='access_case_required')
        book=get_playbook('access')
        step=render_step(book,case['current_step'],{})
        if not step or step['id']!='access_backup':
            return err('Complete the primary access checks before requesting the backup key.',code='backup_not_authorized',expected_step=step['id'] if step else None)
        reviewed=self.repo.backup_access(booking['unitResourceId'])
        self._audit(call_id,booking,'backup_access_requested',booking['unitResourceId'])
        if not reviewed:
            return {
                'ok':True,'available':False,'code':None,
                'message':'No reviewed backup credential is available. Record backup_unavailable and escalate; never invent a code.',
            }
        return {
            'ok':True,'available':True,'code':reviewed['code'],'location':reviewed['location'],
            'instructions':reviewed['instructions'],'source':{'article_id':reviewed['article_id'],'revision':reviewed['revision']},
            'scope':'verified_current_reservation',
            'message':'Read the exact location and code only to this verified guest, then record backup_provided.',
        }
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
            if score:
                guidance=reviewed[2]
                if aid=='kne-68cf4ec7d881':
                    extras=(r.get('pricing') or {}).get('extras') or []
                    has_space=any(any(word in str(extra.get('name') or '').casefold() for word in ('garage','parking','parkplatz','stellplatz')) for extra in extras)
                    guidance += (' This verified reservation includes a paid garage-space extra. Use space 17, enter from Kanalgasse, and find the remote in the kitchen drawer left of the stove.' if has_space else
                                 ' This verified reservation does not show a parking-space extra; do not promise garage access or availability.')
                hits.append((score,{'article_id':aid,'title':rev.get('title'),'revision':reviewed[0],'guidance':guidance,'review_status':'demo summary; validate with Arbio'}))
        hits.sort(key=lambda x:(-x[0],x[1]['article_id']))
        return {'ok':True,'matches':[hit[1] for hit in hits[:3]],'note':'If no matching reviewed guidance, ask clarifying questions or refer to human support. Do not invent actions.'}

    def record_answered_question(self,call_id):
        """Open a short-lived record that the voice turn resolves only after the answer is spoken."""
        booking=self._booking(call_id)
        if not booking: return err('Verify the guest first.',code='verification_required')
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        summary=self.pending_answers.pop(call_id,None) or ANSWERED
        current=self.case_store.get_case(self.call_cases.get(call_id,''))
        if current and current['status'] in ('open','escalated') and current['issue_type']!='voice_call':
            return {'ok':True,'created':False,'case':self._public_case(current),'summary':summary,'note':'The answer belongs to the existing support case.'}
        book={'issue_type':'voice_info','id':'guest_voice_answer','version':1}
        # The live call record itself becomes the answer, so a later problem on the same call cannot swallow it.
        case=self._promote(current,booking,book)
        if case: created=True
        elif current and current['issue_type']=='voice_info':
            # One call is one line in Done today, however many questions it answers.
            case,created=current,False
        else:
            case,created=self.case_store.create_case(booking['resourceId'],booking['unitResourceId'],book,call_id)
        self.call_cases[call_id]=case['id']
        return {'ok':True,'created':created,'case':self._public_case(case),'summary':summary,
                'note':'The case moves to Done today after the spoken assistant turn is posted.'}

    def _promote(self,current,booking,book):
        """Turn this conversation's live placeholder into the case for book, or None when it cannot be."""
        if not (current and current['status']=='open' and current['issue_type'] in ('voice_call','chat_thread')): return None
        return self.case_store.promote_call(current['id'],booking['resourceId'],booking['unitResourceId'],book)

    def start_call(self,call_id):
        """Persist every connected voice call before verification or diagnosis."""
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        current=self.case_store.get_case(self.call_cases.get(call_id,''))
        if current: return {'ok':True,'created':False,'case':self._public_case(current)}
        book={'issue_type':'voice_call','id':'live_voice_call','version':1}
        scope='call_'+call_id
        case,created=self.case_store.create_case(scope,scope,book,call_id)
        # A call started from the guest thread is bound before it connects; without its booking the card
        # would read "Guest" and the transcript could not redact that booking's Wi-Fi password and codes.
        booking=self._booking(call_id)
        if created and booking: case=self.case_store.bind_case(case['id'],booking['resourceId'],booking['unitResourceId'])
        self.call_cases[call_id]=case['id']
        return {'ok':True,'created':created,'case':self._public_case(case)}

    def start_chat(self,thread_id):
        """Persist the guest chat before Gemini starts working, so the board can show it live."""
        booking=self._booking(thread_id)
        if not booking: return err('Open a verified guest thread first.',code='verification_required')
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        current=self.case_store.get_case(self.call_cases.get(thread_id,''))
        if current and current['status'] in ('open','escalated'):
            return {'ok':True,'created':False,'case':self._public_case(current)}
        book={'issue_type':'chat_thread','id':'live_guest_chat','version':1}
        case,created=self.case_store.create_case(
            booking['resourceId'],booking['unitResourceId'],book,thread_id,'chat'
        )
        self.call_cases[thread_id]=case['id']
        return {'ok':True,'created':created,'case':self._public_case(case)}

    def mark_answer_pending(self,call_id,summary=None):
        """Remember that a verified read tool produced information to be spoken."""
        if self._booking(call_id): self.pending_answers[call_id]=summary or ANSWERED

    def clear_answer_pending(self,call_id):
        self.pending_answers.pop(call_id,None)

    def handoff_question(self,call_id,request=''):
        """Create the safe catch-all when no reviewed workflow or answer applies."""
        booking=self._booking(call_id)
        if not booking: return err('Verify the guest first.',code='verification_required')
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        self.pending_answers.pop(call_id,None)
        current=self.case_store.get_case(self.call_cases.get(call_id,''))
        book={'issue_type':'guest_question','id':'guest_question_handover','version':1}
        # The model writes this from the guest's words, so it is cut short and kept to one line before it becomes a card title.
        wanted=issue_title(request) if str(request or '').strip() else ''; first=(booking.get('guest') or {}).get('firstName') or 'The guest'
        case=self._promote(current,booking,book)
        if case:
            created=True
        elif current and current['status'] in ('open','escalated') and current['issue_type']!='voice_call':
            detail=self.case_store.detail(current['id'])
            # The spoken-phrase backup may have opened this ticket before the model named the request.
            if wanted and current['issue_type'] in ('guest_question','guest_chat') and (detail['ticket'] or {}).get('title')!=wanted:
                self.case_store.retitle_ticket(current['id'],wanted); detail=self.case_store.detail(current['id'])
            return {'ok':True,'created':False,'case':self._public_case(current),'ticket':detail['ticket'],
                    'message':'The existing support case remains responsible for this request.'}
        else:
            case,created=self.case_store.create_case(booking['resourceId'],booking['unitResourceId'],book,call_id)
        ticket,ticket_created=self.case_store.escalate_case(
            case['id'],'guest_communication','normal',wanted or HANDOFF_TITLE,
            'Review the redacted call transcript and reply with verified information.',
            f"{first} asked the assistant for this. It is a person's decision, so the assistant promised a follow-up and nothing else.",
        )
        case=self.case_store.get_case(case['id']); self.call_cases[call_id]=case['id']
        return {'ok':True,'created':created,'ticket_created':ticket_created,'case':self._public_case(case),
                'ticket':{key:ticket[key] for key in ('id','team','priority','status','title')},
                'message':'A Guest Communication ticket is open. In one short sentence, tell the guest the team will follow up; offer nothing else and do not claim a live transfer.'}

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
        self.pending_answers.pop(call_id,None)
        book=get_playbook(issue_type)
        if not book: return err('Supported issues are Wi-Fi, heating or hot water, access, cleaning, missing or broken items, and noise.',code='unsupported_issue')
        chain=self._hierarchy(booking)
        if not chain: return err('Apartment data unavailable.',code='apartment_unavailable')
        profile=chain[0].get('profile') or {}; wifi=profile.get('wifiDetails') or {}
        current=self.case_store.get_case(self.call_cases.get(call_id,''))
        incident=self.incidents.find(booking['unitResourceId'],issue_type) if self.incidents else None
        if incident: return self._known_incident(call_id,booking,current,incident)
        case=self._promote(current,booking,book)
        if case: created=True
        else:
            case,created=self.case_store.create_case(booking['resourceId'],booking['unitResourceId'],book,call_id,'chat' if call_id in self.chats else None)
        self.call_cases[call_id]=case['id']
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

    def _known_incident(self,call_id,booking,current,incident):
        """The board already knows why: answer with the cause instead of starting a playbook and a second ticket."""
        first=(booking.get('guest') or {}).get('firstName') or 'the guest'
        where='in the chat' if call_id in self.chats else 'on the call'
        if (call_id,incident['case_id']) not in self.incidents_told:
            self.incidents_told.add((call_id,incident['case_id']))
            book={'issue_type':'known_incident','id':'known_incident_answer','version':1}
            case=self._promote(current,booking,book)
            if not case: case,_=self.case_store.create_case(booking['resourceId'],booking['unitResourceId'],book,call_id,'chat' if call_id in self.chats else None)
            self.case_store.resolve_case(case['id'],f"Known building problem explained to {first} {where}")
            self.call_cases[call_id]=case['id']
            self.incidents.told(incident,first,where)
        instruction=(f"This is already known and is not a fault in the guest's flat: {incident['cause']}. Tell the guest that in one short sentence "
                     'and apologise in a second that nobody told them. Two sentences, nothing more. Do not troubleshoot and do not open a ticket.')
        return {'ok':True,'created':False,'known_incident':{'cause':incident['cause'],'board_case':incident['case_id']},
                'next_step':None,'guest_instruction':instruction,'note':instruction}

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

    SMS_LABELS={'wifi':'Wi-Fi details','backup_access':'backup access details','ticket_summary':'ticket summary'}

    def send_guest_sms(self,call_id,case_id,message_type):
        """Text the verified guest what was just said aloud. The text is composed here, never supplied by the model."""
        message_type=str(message_type or '').strip()
        if message_type not in self.SMS_LABELS: return err('message_type must be wifi, backup_access or ticket_summary.',code='unsupported_message_type')
        case_id=str(case_id or '').strip()
        if message_type=='wifi' and not case_id:
            booking=self._booking(call_id)
            if not booking: return err('Verify the guest first.',code='verification_required')
        else:
            booking,case,failure=self._owned_case(call_id,case_id)
            if failure: return failure
        key=(call_id,case_id,message_type)
        if key in self.texted:
            return {'ok':True,'sent':True,'already_sent':True,'message':'This text was already sent in this call.'}
        listing=booking.get('listingName') or 'your apartment'
        if message_type=='wifi':
            # Same gate and audit row as reading the password aloud.
            wifi=self.wifi_credentials(call_id)
            if not wifi['ok']: return wifi
            text=f"Arbio: Wi-Fi at {listing}. Network: {wifi['network']} Password: {wifi['password']}"
        elif message_type=='backup_access':
            backup=self.backup_key(call_id,case_id)
            if not backup['ok']: return backup
            if not backup['available']: return err('No reviewed backup access is available to text.',code='backup_unavailable')
            text=f"Arbio: backup entry for {listing}. {backup['location']} Code: {backup['code']}. {backup['instructions']}"
        else:
            ticket=(self.case_store.detail(case['id']) or {}).get('ticket')
            if not ticket: return err('Create the ticket before texting its summary.',code='ticket_required')
            team=TEAM_LABELS.get(ticket['team'],ticket['team'])
            text=f"Arbio: ticket {ticket['id']} is open with {team}, {ticket['priority']} priority. {case['summary']}"
        result=self.sender((booking.get('guest') or {}).get('phone'),text)
        if not result['sent']:
            return {'ok':False,'sent':False,'code':result['error'],'error':'The text could not be sent. Tell the guest you could not send one.'}
        self.texted.add(key)
        self._audit(call_id,booking,f'sms_sent_{message_type}',booking['unitResourceId'])
        if case_id: self.case_store.record_event(case_id,'guest_sms_sent',message_type,{'message_type':message_type,'label':self.SMS_LABELS[message_type],'to':result['to']})
        return {'ok':True,'sent':True,'to':result['to'],'message':'The text has been sent.'}

    def text_guest(self,reservation_id,text):
        """A staff reply as a text to the case's guest. Local staff UI only; not an MCP tool."""
        booking=self.repo.booking(reservation_id) if reservation_id else None
        result=self.sender(((booking or {}).get('guest') or {}).get('phone'),text) if booking else {'sent':False,'to':None,'error':'phone_unavailable'}
        return result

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

    def _board_case(self,case_id,zone):
        detail=self.case_store.detail(case_id)
        if not detail: return None
        case=detail['case']
        booking=self.repo.booking(case['reservation_id']) or {}
        chain=self._hierarchy(booking) if booking.get('unitResourceId') else []
        flat=((chain[0].get('profile') or {}).get('name') if chain else None) or booking.get('listingName') or 'Apartment'
        city=next((node.get('city') for node in chain if node.get('layer')=='city'),None)
        return board_case(detail,booking,flat,city,get_playbook(case['issue_type']),zone)

    def staff_cases(self,timezone_name='Europe/Berlin'):
        """Every unresolved case, shaped for the staff board. Local staff UI only; not an MCP tool."""
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        zone=ZoneInfo(timezone_name)
        cases=[self._board_case(case['id'],zone) for case in self.case_store.active_cases()]
        return {'ok':True,'cases':[case for case in cases if case]}

    def staff_case(self,case_id,timezone_name='Europe/Berlin'):
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        case=self._board_case(str(case_id or '').strip(),ZoneInfo(timezone_name))
        if not case: return err('Support case not found.',code='case_not_found')
        return {'ok':True,'case':case}

    def advance_staff_case(self,case_id,by,timezone_name='Europe/Berlin'):
        """A person takes the ticket, then marks it resolved. Local staff UI only; not an MCP tool."""
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        case_id=str(case_id or '').strip(); person=' '.join(str(by or '').split())[:80] or 'Staff'
        detail=self.case_store.detail(case_id)
        if not detail: return err('Support case not found.',code='case_not_found')
        try:
            if not detail['ticket']:
                # A dropped call has no ticket yet; following up on it opens one for Guest Communication.
                self.case_store.escalate_case(case_id,'guest_communication','high','Follow up after a dropped call',
                                              'The call ended before the playbook finished.','The call ended before the playbook finished.')
            self.case_store.advance_ticket(case_id,person)
        except CaseStoreError as exc:
            return err(str(exc),code=exc.code)
        return self.staff_case(case_id,timezone_name)

    def add_case_message(self,case_id,who,kind,text,timezone_name='Europe/Berlin',event_type='message'):
        """Append a call turn or a staff reply to a live case. Local staff UI and voice worker only; not an MCP tool."""
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        case_id=str(case_id or '').strip()
        try:
            # Only call turns prove the call is still going; a staff reply must not hide a dropped call.
            self.case_store.add_message(case_id,event_type,{'who':who,'kind':kind,'text':text},touch=kind!='staff')
        except CaseStoreError as exc:
            return err(str(exc),code=exc.code)
        return self.staff_case(case_id,timezone_name)

    def handled_today(self,day=None,timezone_name='Europe/Berlin'):
        if not self._workflow_ready(): return err('Case workflow is unavailable.',code='workflow_unavailable')
        try:
            zone=ZoneInfo(timezone_name)
            target=date.fromisoformat(day) if day else datetime.now(zone).date()
        except (ValueError,TypeError):
            return err('date must use YYYY-MM-DD.',code='invalid_date')
        start=datetime.combine(target,clock_time.min,zone).astimezone(timezone.utc)
        end=(datetime.combine(target,clock_time.min,zone)+timedelta(days=1)).astimezone(timezone.utc)
        items=[]
        for case in self.case_store.resolved_between(start.isoformat(),end.isoformat()):
            book=get_playbook(case['issue_type'])
            unit=self.repo.unit(case['unit_id']) or {}
            flat=(unit.get('profile') or {}).get('name') or 'Apartment'
            resolved=datetime.fromisoformat(case['resolved_at']).astimezone(zone)
            # A chat answer has no playbook; its summary already reads as the feed line.
            detail=self.case_store.detail(case['id']) if book else None
            text=(f"{book['title']} "+('ticket resolved by the team' if detail['ticket']
                                       else 'solved in the guest chat' if channel(detail['events'])=='chat' else 'solved during the guest call')
                  if book else case['summary'] or case['issue_type'])
            items.append({
                'id':case['id'],
                'at':resolved.strftime('%H:%M'),
                'text':text,
                'flat':flat,
                # Done today is still an audit trail: keep the safe staff read model so the
                # operator can reopen the completed case and read the past conversation.
                'case':self._board_case(case['id'],zone),
            })
        return {'ok':True,'date':target.isoformat(),'items':items}

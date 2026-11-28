"""Guest-scoped read-only tools. Mock verification is NOT production authentication."""
import re
import time
import unicodedata
from datetime import date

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
    def __init__(self, repo, snapshot_date):
        self.repo=repo; self.snapshot_date=date.fromisoformat(snapshot_date[:10]); self.sessions={}; self.attempts={}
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

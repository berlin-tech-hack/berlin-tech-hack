import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import telemetry
from board import BoardStore
from case_store import CaseStore
from copilot import Copilot
from playbooks import playbook

SNAPSHOT=Path(__file__).resolve().parents[2]/'frontend'/'src'/'data'/'snapshot.json'
ZONE=ZoneInfo('Europe/Berlin')

def unit(uid,pms,name,password,lock):
    return {'resourceId':uid,'layer':'unit','pmsId':pms,'parent':'7001.7101.7202','maxOccupancy':4,
            'profile':{'name':name,'technical':{'heating':'Gas boiler'},'wifiDetails':{'ssid':name,'password':password}},
            'operationalInfo':{'notes':'Backup keybox code 2580. Owner mobile +49 170 1234567.'},
            'accessInfo':{'checkInSteps':[{'lock':{'classification':'primary','smartLockResourceId':lock}}]}}

def booking(rid,uid,name):
    return {'resourceId':rid,'unitResourceId':uid,'arrivalDate':'2026-11-26','departureDate':'2026-12-01','paymentState':'paid',
            'guest':{'fullName':name,'firstName':name.split()[0],'preferredLanguage':'it','email':'anna@guest.example','phone':'+48 600 100 200',
                     'composition':{'adults':2,'children':1}}}

class FakeRepository:
    # Loft 31 and its neighbour share a building; only Loft 31 may appear in its case's dossier.
    units_={'unt-a':unit('unt-a','7001.7101.7202.7304','Lindenhof Loft 31','Dachboden-3376','lock-a'),
            'unt-b':unit('unt-b','7001.7101.7202.7303','Neighbour Flat','Nachbar-9911','lock-b')}
    parents={'7001.7101.7202':{'resourceId':'bld-1','layer':'building','parent':'7001.7101'},
             '7001.7101':{'resourceId':'prp-0efd576848a5','layer':'property','parent':'7001','profile':{'name':'Lindenhof'}},
             '7001':{'resourceId':'cty-1','layer':'city','city':'Berlin'}}
    bookings={'rsv-a':booking('rsv-a','unt-a','Anna Zielińska'),'rsv-b':booking('rsv-b','unt-b','Anna Zielińska')}
    def booking(self,rid): return self.bookings.get(rid)
    def unit(self,uid): return self.units_.get(uid)
    def units(self): return list(self.units_.values())
    def parent(self,pms): return self.parents.get(pms)
    def access_codes(self,rid): return [{'code':{'rsv-a':'446749','rsv-b':'135791'}[rid]}]
    def lock_devices(self,ids):
        return [{'name':f'Lock {i}','batteryLevel':47,'status':'online'} for i in ids]
    def knowledge(self):
        def article(title,body,target): return {'status':'published','latestRevision':{'title':title,'bodyMarkdown':body},'links':[{'linkMode':'include','resourceId':target}]}
        return [article('Loft boiler','F.28: reset once. Key box code 1937.','unt-a'),
                article('Neighbour secrets','Neighbour door code 8642','unt-b'),
                article('Lindenhof heating','Weekend line 030 23125 299','prp-0efd576848a5')]

class FakeStaff:
    def jobs(self,uid):
        return [{'name':f'Job for {uid}','status':'not_started','department':'maintenance','notes':f'notes {uid}','unitResourceId':uid}]
    def technicians(self,city): return [{'name':'Haustechnik Kowalczyk','attributes':{'city':city,'availability':'Weekend 180 EUR'}}]

def resolve(document):
    # rsv-b is the same name on the neighbour flat: the copilot must drop it, not trust the board's ids.
    return ('unt-a',['rsv-a','rsv-b']) if document['id']=='S01' else ('unt-b',[]) if document['id']=='S03' else (None,[])

class CopilotTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        path=Path(temp.name)/'cases.sqlite3'
        self.board=BoardStore(path); self.board.seed(SNAPSHOT,resolve)
        self.store=CaseStore(path)
        self.copilot=Copilot(FakeRepository(),FakeStaff(),self.board,self.store,ZONE,'2026-11-28T10:00:00+01:00',generate=self.fake_gemini)
        self.answer=threading.Event()
        patcher=mock.patch.object(telemetry,'log_trace'); patcher.start(); self.addCleanup(patcher.stop)
        self.reply={'suggested_reply':'Ciao Anna, il codice è 446749.','tips':['Urgent: respond at once.','Owner limit 300 EUR.'],
                    'looked_up_facts':[{'label':'Lock','value':'47%','source':'Lock status'},{'label':'Made up','value':'999 EUR','source':'Playbook policy'}],
                    'recommended_action':{'text':'Book the technician','team':'pm','rule_id':'invented_rule'}}

    def fake_gemini(self,prompt,**kwargs):
        self.answer.wait(2)
        return {'candidates':[{'content':{'parts':[{'text':json.dumps(self.reply)}]}}]}

    def assert_clean(self,text):
        for secret in ('Dachboden-3376','446749','1937','2580','+48 600 100 200','anna@guest.example','030 23125 299'):
            self.assertNotIn(secret,text)
        for other in ('Nachbar-9911','135791','8642','Neighbour secrets','notes unt-b','rsv-b','lock-b','Lock lock-b'):
            self.assertNotIn(other,text)

    def test_board_dossier_holds_only_its_own_unit_and_no_credentials(self):
        dossier=self.copilot.dossier('S01')
        text=json.dumps(dossier,ensure_ascii=False)
        self.assert_clean(text)
        self.assertEqual([g['name'] for g in dossier['guests']],['Anna Zielińska'])
        self.assertEqual([k['title'] for k in dossier['knowledge']],['Loft boiler','Lindenhof heating'])
        # The fake booking prefers Italian, but Anna writes in English: the reply follows what she writes.
        self.assertEqual((dossier['language'],dossier['preferred_language']),('English','Italian'))
        self.assertEqual(dossier['policy']['approval_rules'][0]['limit_eur'],300)
        # The neighbour's case is named as a sibling, but none of its data comes along.
        self.assertEqual([(c['id'],c['relation']) for c in dossier['other_open_cases']],[('S03','same building')])

    def test_live_case_dossier_scrubs_contact_details_from_the_thread(self):
        case,_=self.store.create_case('rsv-a','unt-a',playbook('heating'),'c'*32)
        self.store.add_message(case['id'],'message',{'who':'Anna','kind':'guest','text':'Call me on +48 600 100 200 or anna@guest.example. Wifi: Loft / Dachboden-3376'},True)
        text=json.dumps(self.copilot.dossier(case['id']),ensure_ascii=False)
        self.assert_clean(text)
        self.assertIn('Call me on [withheld]',text)

    def test_gemini_answer_is_checked_scrubbed_and_cached_per_event(self):
        first=self.copilot.copilot('S01')['copilot']
        self.assertEqual((first['source'],first['pending']),('fallback',True))
        self.answer.set()
        for _ in range(100):
            result=self.copilot.copilot('S01')['copilot']
            if not result['pending']: break
            time.sleep(0.02)
        self.assertEqual(result['source'],'gemini')
        self.assert_clean(json.dumps(result,ensure_ascii=False))
        self.assertEqual([f['label'] for f in result['looked_up_facts']],['Lock'])
        self.assertIsNone(result['recommended_action']['rule_id'])
        self.answer.clear()
        self.board.add_message('S01','Anna','guest','Still cold.',ZONE)
        self.assertEqual(self.copilot.copilot('S01')['copilot']['source'],'fallback')
        self.assertEqual(self.copilot.copilot('missing').get('code'),'case_not_found')

if __name__=='__main__': unittest.main()

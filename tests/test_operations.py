import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from operations import Operations

class FakeRepository:
    r={'resourceId':'rsv-1','externalId':'123','channelReservationId':'ABC','unitResourceId':'unt-1','isCurrent':True,'lifecycleState':'checked_in','arrivalDate':'2026-11-27','departureDate':'2026-11-30','listingName':'Test studio','guest':{'firstName':'A','lastName':'Müller','phone':'private'}}
    u={'resourceId':'unt-1','pmsId':'1.2.3.4','parent':'1.2.3','profile':{'name':'Test studio','wifiDetails':{'ssid':'demo-net','password':'secret','routerLocation':'TV shelf'}}}
    p={'1.2.3':{'resourceId':'bld-1','parent':'1.2','layer':'building'},'1.2':{'resourceId':'prp-1','parent':'1','layer':'property'},'1':{'resourceId':'cty-1','layer':'city','city':'Berlin'}}
    def find_booking(self,ref): return [self.r] if ref in ('123','ABC','rsv-1') else []
    def booking(self,rid): return self.r if rid=='rsv-1' else None
    def unit(self,uid): return self.u if uid=='unt-1' else None
    def parent(self,pms): return self.p.get(pms)
    def knowledge(self):
        def article(id,scope,mode='include',revision=1):
            return {'resourceId':id,'status':'published','aiEligible':True,'latestRevision':{'revision':revision,'title':'wifi heating','bodyMarkdown':'SECRET RAW'},'links':[{'resourceId':scope,'linkMode':mode}]}
        return [article('kne-354d3eb61abf','prp-1'),article('kne-4ce8284acf81','unt-other'),article('kne-940f5a5a1162','cty-1',revision=99),article('kne-c8bca49063ac','prp-1','exclude')]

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

if __name__=='__main__': unittest.main()

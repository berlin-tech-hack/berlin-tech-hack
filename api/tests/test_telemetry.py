import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import telemetry

class FakeClient:
    def __init__(self): self.inserts=[]
    def insert(self,table,rows,column_names): self.inserts.append((table,rows,column_names))
    def query(self,*a,**k): return mock.Mock(result_rows=[[0]])

class Failing:
    def insert(self,*a,**k): raise ConnectionError('clickhouse down')
    query=insert

class TelemetryTests(unittest.TestCase):
    def setUp(self): telemetry._reset()

    def test_down_clickhouse_never_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'cases.sqlite3'; sqlite3.connect(path).close()
            with mock.patch.object(telemetry,'_client',return_value=Failing()), mock.patch.object(telemetry,'_case_db',return_value=path):
                telemetry.log_trace('tool','x')
                telemetry.mirror_case_events()

    def test_tool_trace_has_outcome_only(self):
        client=FakeClient()
        ctx=mock.Mock(); ctx.request_context.request.headers={'x-arbio-call-id':'a'*32}
        result={'ok':True,'password':'hunter2'}
        with mock.patch.object(telemetry,'_client',return_value=client), mock.patch.object(telemetry,'mirror_case_events'):
            telemetry._record('get_wifi_credentials',{'case_id':'c1','ctx':ctx,'last_name':'Müller'},result,0)
        table,rows,columns=client.inserts[0]
        self.assertEqual(table,'agent_traces')
        self.assertNotIn('hunter2',repr(rows))
        self.assertNotIn('Müller',repr(rows))
        self.assertEqual(rows[0][3],'a'*32)

    def test_mirror_skips_missing_board_events_and_copies_case_events(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'cases.sqlite3'
            con=sqlite3.connect(path)
            con.execute('CREATE TABLE case_events(id INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT,event_type TEXT,step_id TEXT,payload TEXT,created_at TEXT)')
            con.execute("INSERT INTO case_events(case_id,event_type,step_id,payload,created_at) VALUES('c1','step',NULL,'{}','2026-11-28T10:00:00+00:00')")
            con.commit(); con.close()
            client=FakeClient()
            with mock.patch.object(telemetry,'_client',return_value=client), mock.patch.object(telemetry,'_case_db',return_value=path):
                telemetry.mirror_case_events();telemetry.mirror_case_events()
        self.assertEqual(len(client.inserts),1)
        self.assertEqual(client.inserts[0][1][0][:3],['case_events',1,'c1'])

if __name__=='__main__': unittest.main()

import json

class Repository:
    def __init__(self, client): self.client=client
    def _query(self, sql, params=None):
        return [json.loads(row[0]) for row in self.client.query(sql,parameters=params or {}).result_rows]
    def find_booking(self, reference):
        return self._query('SELECT payload FROM reservations WHERE id={ref:String} OR upper(external_id)=upper({ref:String}) OR upper(channel_id)=upper({ref:String}) LIMIT 3',{'ref':reference})
    def booking(self, rid):
        rows=self._query('SELECT payload FROM reservations WHERE id={id:String} LIMIT 1',{'id':rid}); return rows[0] if rows else None
    def unit(self, uid):
        rows=self._query('SELECT payload FROM units WHERE id={id:String} LIMIT 1',{'id':uid}); return rows[0] if rows else None
    def parent(self, pms):
        rows=self._query('SELECT payload FROM properties WHERE pms_id={id:String} LIMIT 1',{'id':pms}); return rows[0] if rows else None
    def knowledge(self): return self._query('SELECT payload FROM knowledge ORDER BY id')

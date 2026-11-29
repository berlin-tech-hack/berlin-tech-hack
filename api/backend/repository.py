import json


# This is the only reviewed emergency key-box credential in the supplied
# snapshot. Keep backup credentials out of generic knowledge search results:
# they are returned only for the verified reservation's unit and only when the
# access playbook reaches its fallback step.
REVIEWED_BACKUPS = {
    'unt-04d1cfc2733a': {
        'article_id': 'kne-c0ef2ad3446e',
        'revision': 1,
        'code': '1937',
        'location': 'The backup key box is in the bike room in the courtyard.',
        'instructions': 'Use the backup key box in the bike room only after the apartment keypad has failed.',
    },
}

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
    def units(self): return self._query('SELECT payload FROM units ORDER BY id')
    def reservations(self): return self._query('SELECT payload FROM reservations ORDER BY id')
    def reservations_for_guests(self, names):
        return self._query(
            "SELECT payload FROM reservations WHERE JSONExtractString(payload,'guest','fullName') IN {names:Array(String)} ORDER BY id",
            {'names': list(names)},
        )
    def parent(self, pms):
        rows=self._query('SELECT payload FROM properties WHERE pms_id={id:String} LIMIT 1',{'id':pms}); return rows[0] if rows else None
    def knowledge(self): return self._query('SELECT payload FROM knowledge ORDER BY id')
    def access_codes(self, reservation_id):
        return self._query(
            'SELECT payload FROM reservation_access_codes WHERE reservation_id={id:String} ORDER BY id',
            {'id': reservation_id},
        )
    def entry_guide(self, reservation_id):
        rows=self._query(
            'SELECT payload FROM reservation_entry_guides WHERE reservation_id={id:String} LIMIT 1',
            {'id': reservation_id},
        )
        return rows[0] if rows else None
    def lock_devices(self, device_ids):
        ids=list(dict.fromkeys(str(value) for value in device_ids if value))
        if not ids: return []
        return self._query(
            'SELECT payload FROM smart_lock_devices WHERE id IN {ids:Array(String)} ORDER BY id',
            {'ids': ids},
        )
    def backup_access(self, unit_id):
        reviewed=REVIEWED_BACKUPS.get(unit_id)
        if not reviewed: return None
        for article in self.knowledge():
            revision=article.get('latestRevision') or {}
            included=any(
                link.get('linkMode')=='include' and link.get('resourceId')==unit_id
                for link in article.get('links') or []
            )
            if (article.get('resourceId')==reviewed['article_id']
                    and article.get('status')=='published'
                    and article.get('aiEligible') is True
                    and revision.get('revision')==reviewed['revision']
                    and included):
                return dict(reviewed)
        return None

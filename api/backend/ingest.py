"""Import the upstream snapshot; no scenario events are applied."""
import argparse
import json
from datetime import datetime
from urllib.request import urlopen
from access_data import reservation_entry_guides
from config import DATA, db, required

FILES = ('properties.json','units.json','reservations.json','conversations.json','knowledge.json',
         'people.json','smart_locks.json','cleaning_and_repairs.json','emails.json','situations.json','_meta.json')
CORE = {'reservations':'reservations.json','units':'units.json','properties':'properties.json','knowledge':'knowledge.json'}
BASE='https://raw.githubusercontent.com/Namainchick/arbio-bbh-2026/main/data/'


def replace_guest_scoped_table(client, table, records, reservation_key=None, lock_key=None):
    stage=table+'_staging'
    client.command(f'DROP TABLE IF EXISTS {stage}')
    client.command(f'CREATE TABLE {stage} (id String, reservation_id String, smart_lock_id String, payload String) ENGINE=MergeTree ORDER BY id')
    rows=[]
    for record in records:
        rows.append([
            str(record.get('resourceId') or ''),
            str(record.get(reservation_key) or '') if reservation_key else '',
            str(record.get(lock_key) or '') if lock_key else '',
            json.dumps(record,ensure_ascii=False),
        ])
    if rows:
        client.insert(stage,rows,column_names=['id','reservation_id','smart_lock_id','payload'])
    client.command(f'CREATE TABLE IF NOT EXISTS {table} AS {stage}')
    client.command(f'EXCHANGE TABLES {table} AND {stage}')
    client.command(f'DROP TABLE {stage}')
    print(f'{table}: {len(rows)} rows')


def replace_core_tables(client,raw):
    # Separate staging tables: no duplicate imports; stop MCP while replacing snapshot.
    for table,filename in CORE.items():
        stage=table+'_staging'
        client.command(f'DROP TABLE IF EXISTS {stage}')
        client.command(f'CREATE TABLE {stage} (id String, pms_id String, parent String, unit_id String, external_id String, channel_id String, payload String) ENGINE=MergeTree ORDER BY id')
        rows=[]
        for record in raw[filename]:
            value=lambda key: str(record.get(key) or '')
            rows.append([value('resourceId'),value('pmsId'),value('parent'),value('unitResourceId'),value('externalId'),value('channelReservationId'),json.dumps(record,ensure_ascii=False)])
        client.insert(stage,rows,column_names=['id','pms_id','parent','unit_id','external_id','channel_id','payload'])
        client.command(f'CREATE TABLE IF NOT EXISTS {table} AS {stage}')
        client.command(f'EXCHANGE TABLES {table} AND {stage}')
        client.command(f'DROP TABLE {stage}')
        print(f'{table}: {len(rows)} rows')


STAFF = {'cleaning_and_repairs':('cleaning_and_repairs.json','jobId'),'conversations':('conversations.json','id'),
         'people':('people.json','_id'),'emails':('emails.json','id')}


def replace_staff_tables(client,raw):
    # Never granted to arbio_reader: these hold guest emails and internal notes the voice agent must not see.
    for table,(filename,id_key) in STAFF.items():
        stage=table+'_staging'
        client.command(f'DROP TABLE IF EXISTS {stage}')
        client.command(f'CREATE TABLE {stage} (id String, reservation_id String, unit_id String, payload String) ENGINE=MergeTree ORDER BY id')
        rows=[[str(r[id_key]),str(r.get('reservationResourceId') or ''),str(r.get('unitResourceId') or ''),json.dumps(r,ensure_ascii=False)] for r in raw[filename]]
        client.insert(stage,rows,column_names=['id','reservation_id','unit_id','payload'])
        client.command(f'CREATE TABLE IF NOT EXISTS {table} AS {stage}')
        client.command(f'EXCHANGE TABLES {table} AND {stage}')
        client.command(f'DROP TABLE {stage}')
        print(f'{table}: {len(rows)} rows')


def replace_archive(client,raw):
    # Archive all files exactly as parsed; not exposed to the MCP reader.
    client.command('DROP TABLE IF EXISTS source_snapshot_staging')
    client.command('CREATE TABLE source_snapshot_staging (filename String, payload String) ENGINE=MergeTree ORDER BY filename')
    client.insert('source_snapshot_staging',[[name,json.dumps(value,ensure_ascii=False)] for name,value in raw.items()])
    client.command('CREATE TABLE IF NOT EXISTS source_snapshot AS source_snapshot_staging')
    client.command('EXCHANGE TABLES source_snapshot AND source_snapshot_staging')
    client.command('DROP TABLE source_snapshot_staging')

def download():
    DATA.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        with urlopen(BASE+name, timeout=30) as response:
            raw=response.read()
        json.loads(raw)
        (DATA/name).write_bytes(raw)
        print('Downloaded',name)

def load_snapshot():
    raw={name:json.loads((DATA/name).read_text()) for name in FILES}
    for table, filename in CORE.items():
        records=raw[filename]
        if not isinstance(records,list) or not all(isinstance(r,dict) and r.get('resourceId') for r in records):
            raise ValueError(f'Unexpected schema in {filename}')
        if len({r['resourceId'] for r in records}) != len(records):
            raise ValueError(f'Duplicate resourceId in {filename}')
    unit_ids={r['resourceId'] for r in raw['units.json']}
    pms_ids={r['pmsId'] for r in raw['properties.json']}
    if any(r['unitResourceId'] not in unit_ids for r in raw['reservations.json']):
        raise ValueError('Reservation points to unknown unit')
    if any(r.get('parent') not in pms_ids for r in raw['units.json']):
        raise ValueError('Unit parent missing from properties')
    datetime.fromisoformat(raw['_meta.json']['snapshotAt'])
    return raw

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--download',action='store_true')
    p.add_argument('--guest-scoped-only',action='store_true',help='replace only lock/access tables while MCP continues reading core tables')
    args=p.parse_args()
    if args.download and args.guest_scoped_only: p.error('--download cannot be combined with --guest-scoped-only')
    if args.download: download()
    raw=load_snapshot()
    client=db(False)
    if not args.guest_scoped_only:
        replace_core_tables(client,raw)
        replace_staff_tables(client,raw)
    locks=raw['smart_locks.json']
    replace_guest_scoped_table(client,'smart_lock_devices',locks['devices'])
    replace_guest_scoped_table(
        client,'reservation_access_codes',locks['accessCodes'],
        reservation_key='reservationResourceId',lock_key='smartLockResourceId',
    )
    replace_guest_scoped_table(
        client,'reservation_entry_guides',reservation_entry_guides(raw['conversations.json']),
        reservation_key='reservationResourceId',
    )
    if not args.guest_scoped_only: replace_archive(client,raw)
    # Reader has access only to curated core and guest-scoped tables, never raw scenario archives.
    password=required('CH_READER_PASSWORD')
    if not password.isalnum(): raise ValueError('Reader password must be alphanumeric; setup generates hex')
    client.command(f"CREATE USER IF NOT EXISTS arbio_reader IDENTIFIED WITH sha256_password BY '{password}'")
    client.command(f"ALTER USER arbio_reader IDENTIFIED WITH sha256_password BY '{password}'")
    for table in (*CORE,'smart_lock_devices','reservation_access_codes','reservation_entry_guides'):
        client.command(f'GRANT SELECT ON arbio.{table} TO arbio_reader')
    client.close()
    print('Guest-scoped access data imported.' if args.guest_scoped_only else 'Snapshot imported. No scenario events applied.')

if __name__=='__main__': main()

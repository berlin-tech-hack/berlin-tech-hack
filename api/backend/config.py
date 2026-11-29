import os
from pathlib import Path
from dotenv import load_dotenv
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
DATA = Path(os.getenv('ARBIO_DATA_DIR', str(ROOT / 'data'))).expanduser().resolve()
STATE = Path(os.getenv('ARBIO_STATE_DIR', str(ROOT / 'state'))).expanduser().resolve()
CASE_DB = Path(os.getenv('ARBIO_CASE_DB', str(STATE / 'cases.sqlite3'))).expanduser().resolve()
BOARD_SNAPSHOT = Path(os.getenv('ARBIO_BOARD_SNAPSHOT', str(ROOT.parent / 'frontend' / 'src' / 'data' / 'snapshot.json'))).expanduser().resolve()

def required(key):
    value = os.getenv(key, '').strip()
    if not value:
        raise RuntimeError(f'Missing {key}; run setup.sh')
    return value

def db(readonly=True):
    import clickhouse_connect
    return clickhouse_connect.get_client(host=os.getenv('CH_HOST','127.0.0.1'),
        port=int(os.getenv('CH_PORT','8123')), username='arbio_reader' if readonly else 'arbio',
        password=required('CH_READER_PASSWORD' if readonly else 'CH_PASSWORD'), database='arbio',
        autogenerate_session_id=False)

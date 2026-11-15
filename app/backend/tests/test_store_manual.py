import sqlite3
import tempfile
from pathlib import Path
from datetime import datetime
from unittest.mock import patch
from fastapi.testclient import TestClient
from somnia import db, config
from somnia.main import app
from somnia.seed import seed

def test_status_and_compatibility():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    try:
        seed()
        with TestClient(app) as c:
            def login(user, password):
                token = c.post('/api/v1/auth/merchant/login', json={'username': user, 'password': password}).json()['data']['accessToken']
                return {'Authorization': 'Bearer ' + token}
            manager = login('manager', 'manager123')
            token = c.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
            customer = {'Authorization': 'Bearer ' + token}
            payload = {'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}], 'clientOrderNo': 'first'}
            order = c.post('/api/v1/orders', headers=customer, json=payload).json()['data']
            assert c.put('/api/v1/merchant/store', headers=manager, json={'open': False}).json()['data']['open'] is False
            assert c.get('/api/v1/menu', headers=customer).status_code == 200
            assert c.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['store']['open'] is False
            closed = c.post('/api/v1/orders', headers=customer, json={**payload, 'clientOrderNo': 'more'})
            assert (closed.status_code, closed.json()['code'], closed.json()['message']) == (409, 1002, '门店未营业')
            assert c.post('/api/v1/orders', headers=customer, json=payload).json()['data']['orderId'] == order['orderId']
            assert c.post('/api/v1/merchant/orders/' + order['orderId'] + '/accept', headers=manager).status_code == 200
            legacy = c.put('/api/v1/merchant/store', headers=manager, json={'openTime': '00:00', 'closeTime': '00:00'}).json()['data']
            assert legacy['open'] is False and legacy['openTime'] == '00:00'
            assert c.put('/api/v1/merchant/store', headers=manager, json={'open': True}).json()['data']['open'] is True
            assert c.post('/api/v1/orders', headers=customer, json={**payload, 'clientOrderNo': 'more'}).status_code == 200
    finally:
        db._conn.close(); db._conn = previous

def test_upgrade_captures_status_once():
    previous = db._conn; db._conn = None
    try:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory); raw = sqlite3.connect(path / 'test.db')
            raw.executescript(db.SCHEMA.replace("  is_open       INTEGER NOT NULL DEFAULT 1 CHECK (is_open IN (0, 1)),\n", ''))
            raw.execute("INSERT INTO stores (id,name,open_time,close_time,created_at,updated_at) VALUES ('a','A','09:00','17:00','x','x'),('b','B','17:00','02:00','x','x')")
            raw.commit(); raw.close()
            with patch.multiple(config, DATA_DIR=path, DB_PATH=path / 'test.db'), patch('somnia.utils.local_now', return_value=datetime(2026, 1, 1, 12)):
                assert [r['is_open'] for r in db.connect().execute('SELECT is_open FROM stores ORDER BY id')] == [1, 0]
                db._conn.close(); db._conn = None
                with patch('somnia.utils.local_now', return_value=datetime(2026, 1, 1, 20)):
                    assert [r['is_open'] for r in db.connect().execute('SELECT is_open FROM stores ORDER BY id')] == [1, 0]
                db._conn.close(); db._conn = None
    finally:
        db._conn = previous

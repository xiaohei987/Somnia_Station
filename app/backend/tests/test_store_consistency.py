import sqlite3
from fastapi.testclient import TestClient
from somnia import db
from somnia.main import app
from somnia.seed import seed, TEST_STORE_ID


def test_tables_are_scoped_to_session_and_context_survives_code_rotation():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    try:
        seed()
        db.execute("INSERT INTO stores (id,name,created_at,updated_at) VALUES ('other','Other','x','x')")
        db.execute("INSERT INTO dining_tables (id,store_id,name,table_code,created_at,updated_at) VALUES ('other-table','other','Other table','other-code','x','x')")
        db.execute("INSERT INTO dining_tables (id,store_id,name,table_code,created_at,updated_at) VALUES ('isolated-table',?,'Test table','test-code','x','x')", (TEST_STORE_ID,))
        with TestClient(app) as client:
            assert client.get('/api/v1/tables').status_code == 401
            def headers(code):
                response = client.post('/api/v1/sessions', json={'tableCode': code})
                assert response.status_code == 200, response.text
                return {'Authorization': 'Bearer ' + response.json()['data']['tableToken']}
            a, b, t = headers('t-a1b2c3'), headers('other-code'), headers('test-code')
            for path in ('/api/v1/tables', '/api/v1/session-context', '/api/v1/menu'):
                assert client.get(path, headers=a).headers['cache-control'] == 'no-store'
            def names(auth):
                return {row['name'] for row in client.get('/api/v1/tables', headers=auth).json()['data']['tables']}
            assert 'Other table' not in names(a) and 'Test table' not in names(a)
            assert names(b) == {'Other table'}
            assert 'Test table' in names(t) and 'Other table' not in names(t)
            db.execute("UPDATE dining_tables SET name='Renamed',table_code='new-code' WHERE id='other-table'")
            assert client.get('/api/v1/tables/other-code').status_code == 404
            assert client.get('/api/v1/session-context', headers=b).json()['data']['table']['name'] == 'Renamed'
            assert names(b) == {'Renamed'}
            db.execute("UPDATE dining_tables SET enabled=0 WHERE id='other-table'")
            assert names(b) == set()
            assert client.get('/api/v1/session-context', headers=b).json()['data']['table']['enabled'] is False
    finally:
        db._conn.close()
        db._conn = previous


def test_price_conflict_and_idempotency_preserve_snapshot():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    try:
        seed()
        with TestClient(app) as client:
            token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
            headers = {'Authorization': 'Bearer ' + token}
            item = {'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 2, 'confirmedPrice': 500}
            payload = {'items': [item], 'clientOrderNo': 'attempt-1'}
            db.execute("UPDATE dishes SET price_cents=600 WHERE id='d3001'")
            conflict = client.post('/api/v1/orders', headers=headers, json=payload)
            assert conflict.status_code == 409
            assert conflict.json()['code'] == 1008
            assert conflict.json()['data']['currentPrice'] == 600
            assert db.query_one('SELECT COUNT(*) AS n FROM orders')['n'] == 0
            item['confirmedPrice'] = 600
            payload['clientOrderNo'] = 'attempt-2'
            order = client.post('/api/v1/orders', headers=headers, json=payload).json()['data']
            assert order['amount']['total'] == 1200
            db.execute("UPDATE dishes SET price_cents=700 WHERE id='d3001'")
            db.execute("UPDATE dining_tables SET enabled=0 WHERE table_code='t-a1b2c3'")
            retry = client.post('/api/v1/orders', headers=headers, json=payload)
            assert retry.status_code == 200 and retry.json()['data']['orderId'] == order['orderId']
            assert retry.json()['data']['amount']['total'] == 1200
            new = client.post('/api/v1/orders', headers=headers, json={**payload, 'clientOrderNo': 'attempt-3'})
            assert new.json()['code'] == 1003
    finally:
        db._conn.close()
        db._conn = previous


def test_order_validation_serializes_with_concurrent_menu_write(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from somnia import specs

    previous = db._conn
    path = tmp_path / 'concurrency.db'
    db._conn = sqlite3.connect(str(path), check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    entered, release, written = Event(), Event(), Event()
    original = specs.for_dish
    def pause(row):
        entered.set()
        assert release.wait(5)
        return original(row)
    try:
        seed()
        monkeypatch.setattr(specs, 'for_dish', pause)
        with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
            token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
            headers = {'Authorization': 'Bearer ' + token}
            payload = {'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}], 'clientOrderNo': 'race'}
            order = pool.submit(client.post, '/api/v1/orders', headers=headers, json=payload)
            assert entered.wait(5)
            def update():
                conn = sqlite3.connect(str(path), timeout=5)
                try:
                    conn.execute("UPDATE dishes SET price_cents=600 WHERE id='d3001'")
                    conn.commit()
                    written.set()
                finally:
                    conn.close()
            writer = pool.submit(update)
            assert not written.wait(.2)
            release.set()
            response = order.result(timeout=5)
            writer.result(timeout=5)
            assert response.status_code == 200, response.text
            assert response.json()['data']['amount']['total'] == 500
            conflict = client.post('/api/v1/orders', headers=headers, json={**payload, 'clientOrderNo':'after-race'})
            assert conflict.json()['code'] == 1008
    finally:
        release.set()
        db._conn.close()
        db._conn = previous


def test_renamed_table_is_consistent_in_order_and_service_call():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    try:
        seed()
        with TestClient(app) as client:
            token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
            customer = {'Authorization': 'Bearer ' + token}
            login = client.post('/api/v1/auth/merchant/login', json={'username':'manager','password':'manager123'}).json()['data']
            merchant = {'Authorization': 'Bearer ' + login['accessToken']}
            table = client.get('/api/v1/session-context', headers=customer).json()['data']['table']
            response = client.put('/api/v1/merchant/tables/' + table['id'], headers=merchant, json={'name':'新桌名'})
            assert response.status_code == 200
            order = client.post('/api/v1/orders', headers=customer, json={'items':[{'dishId':'d3001','skuId':'d3001-bland','quantity':1,'confirmedPrice':500}], 'clientOrderNo':'rename-order'}).json()['data']
            call = client.post('/api/v1/service-calls', headers=customer, json={'kind':'service'}).json()['data']
            assert client.get('/api/v1/session-context', headers=customer).json()['data']['table']['name'] == '新桌名'
            assert client.get('/api/v1/merchant/orders/' + order['orderId'], headers=merchant).json()['data']['table']['name'] == '新桌名'
            calls = client.get('/api/v1/merchant/service-calls', headers=merchant).json()['data']['list']
            item = next(c for c in calls if c['id'] == call['id'])
            assert item['table']['name'] == '新桌名'
            assert client.post('/api/v1/merchant/service-calls/' + call['id'] + '/resolve', headers=merchant).json()['data']['status'] == 'resolved'
    finally:
        db._conn.close()
        db._conn = previous


def test_disabled_category_hides_dishes_and_rejects_stale_cart():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    try:
        seed()
        with TestClient(app) as client:
            token = client.post('/api/v1/sessions', json={'tableCode':'t-a1b2c3'}).json()['data']['tableToken']
            headers = {'Authorization':'Bearer '+token}
            category = db.query_one("SELECT category_id FROM dishes WHERE id='d3001'")['category_id']
            db.execute('UPDATE categories SET enabled=0 WHERE id=?', (category,))
            menu = client.get('/api/v1/menu', headers=headers).json()['data']['categories']
            assert all(d['id'] != 'd3001' for c in menu for d in c['dishes'])
            order = client.post('/api/v1/orders', headers=headers, json={'items':[{'dishId':'d3001','skuId':'d3001-bland','quantity':1,'confirmedPrice':500}]})
            assert order.status_code == 409 and order.json()['code'] == 1001
    finally:
        db._conn.close()
        db._conn = previous


def test_tester_cannot_create_real_checkout():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    try:
        seed()
        with TestClient(app) as client:
            login = client.post('/api/v1/auth/merchant/login', json={'username':'test','password':'test123?'}).json()['data']
            headers = {'Authorization':'Bearer ' + login['accessToken']}
            result = client.post('/api/v1/merchant/service-calls/not-a-real-call/checkout', headers=headers, json={'channel':1})
            assert result.status_code == 403 and result.json()['code'] == 4030
            assert db.query_one('SELECT COUNT(*) AS n FROM table_checkouts')['n'] == 0
    finally:
        db._conn.close()
        db._conn = previous

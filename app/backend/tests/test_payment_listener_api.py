import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from somnia import db, payment_listener_inbox
from somnia.deps import require_merchant
from somnia.main import app
from somnia.routers import payment_listener
from somnia.seed import TEST_STORE_ID


@pytest.fixture
def env(monkeypatch):
    old = db._conn
    conn = sqlite3.connect(':memory:', check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(db.SCHEMA + payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
    db._conn = conn
    who = {'id': 'manager', 'store_id': 'store', 'role': 'manager'}
    app.dependency_overrides[require_merchant] = lambda: who
    monkeypatch.setattr(payment_listener, '_settings', lambda _: {'base_url': 'http://localhost', 'secret': 'secret'})
    monkeypatch.setattr(payment_listener, '_trusted_channel', lambda *args: True)
    class Vmq:
        calls = []
        fail = False
        def __init__(self, *_): pass
        def listener_heartbeat(self): pass
        def state(self): return {'state': '1', 'lastheart': str(int(time.time() * 1000))}
        def listener_push(self, channel, cents, timestamp_ms=None):
            self.calls.append((channel, cents))
            if self.fail:
                raise payment_listener.VmqError('unknown')
    monkeypatch.setattr(payment_listener, 'VmqClient', Vmq)
    yield TestClient(app, base_url="https://testserver"), who, Vmq
    app.dependency_overrides.clear()
    conn.close()
    db._conn = old


def pair(client):
    code = client.post('/api/v1/merchant/payment-listener/pair-code').json()['data']['code']
    response = client.post('/api/v1/payment-listener/pair', json={'code': code})
    assert response.status_code == 200
    assert client.post('/api/v1/payment-listener/pair', json={'code': code}).status_code == 401
    return {'Authorization': 'Bearer ' + response.json()['data']['deviceToken']}


def test_pair_replace_revoke_and_permissions(env):
    client, who, _ = env
    who['store_id'] = TEST_STORE_ID
    assert client.post('/api/v1/merchant/payment-listener/pair-code').status_code == 403
    who['store_id'] = 'store'
    old = pair(client)
    assert client.post('/api/v1/payment-listener/heartbeat', headers=old).status_code == 200
    new = pair(client)
    assert client.post('/api/v1/payment-listener/heartbeat', headers=old).status_code == 401
    assert client.post('/api/v1/payment-listener/heartbeat', headers=new).status_code == 200
    assert client.post('/api/v1/merchant/payment-listener/revoke').status_code == 200
    assert client.post('/api/v1/payment-listener/heartbeat', headers=new).status_code == 401


def test_events_concurrent_dedup_and_uncertain_result(env):
    client, _, vmq = env
    headers = pair(client)
    assert client.post('/api/v1/payment-listener/heartbeat', headers=headers).status_code == 200
    body = {'eventId': 'a'*32, 'channel': 1, 'amountCents': 100}
    vmq.fail = True
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: client.post('/api/v1/payment-listener/events', headers=headers, json=body).status_code, range(12)))
    assert results == [200] * 12
    assert vmq.calls == [(1, 100)]
    assert db.query_one('SELECT state FROM payment_listener_events')['state'] == 'review'
    assert client.post('/api/v1/payment-listener/events', headers=headers, json={**body, 'amountCents': 101}).status_code == 409
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['state'] == 'review'
    assert client.post('/api/v1/payment-listener/events', headers=headers, json={**body, 'eventId': 'b'*32}).status_code == 200
    assert len(vmq.calls) == 2


def test_insecure_requests_and_device_scope(env):
    client, who, _ = env
    headers = pair(client)
    assert client.post('http://testserver/api/v1/payment-listener/heartbeat', headers=headers).status_code == 403
    assert client.post('/api/v1/merchant/payment-listener/pair-code', headers=headers).status_code == 200  # manager override, not device auth
    app.dependency_overrides.clear()
    assert client.get('/api/v1/merchant/payment-listener/status', headers=headers).status_code == 401


def test_review_resolution_is_audited_and_never_replays(env):
    client, _, vmq = env
    headers = pair(client)
    assert client.post('/api/v1/payment-listener/heartbeat', headers=headers).status_code == 200
    event = {'eventId': 'c'*32, 'channel': 2, 'amountCents': 250}
    vmq.fail = True
    assert client.post('/api/v1/payment-listener/events', headers=headers, json=event).status_code == 200
    item = client.get('/api/v1/merchant/payment-listener/events').json()['data']['list'][0]
    assert item['state'] == 'review'
    path = '/api/v1/merchant/payment-listener/events/' + event['eventId'] + '/resolve'
    assert client.post(path, json={'deviceId': item['device_id'], 'reason': 'checked'}).status_code == 200
    assert client.post('/api/v1/payment-listener/events', headers=headers, json=event).status_code == 200
    assert vmq.calls == [(2, 250)]
    assert db.query_one('SELECT reason FROM payment_listener_resolutions')['reason'] == 'checked'

def test_device_review_holds_online_and_clears_only_on_explicit_next_heartbeat(env):
    client, _, _ = env
    headers = pair(client)
    assert client.post('/api/v1/payment-listener/heartbeat', headers=headers, json={'needsReview': True}).status_code == 200
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['state'] == 'review'
    assert client.post('/api/v1/payment-listener/events', headers=headers, json={'eventId': 'd'*32, 'channel': 1, 'amountCents': 100}).status_code == 409
    assert client.post('/api/v1/payment-listener/heartbeat', headers=headers, json={'needsReview': False}).status_code == 200
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['state'] != 'review'


def test_auto_authorization_replaces_device_and_keeps_events(env):
    client, who, _ = env
    endpoint = '/api/v1/merchant/payment-listener/authorize'
    assert client.post('http://testserver' + endpoint).status_code == 403
    who['store_id'] = TEST_STORE_ID
    assert client.post(endpoint).status_code == 403
    who['store_id'] = 'store'
    old = client.post(endpoint).json()['data']
    old_headers = {'Authorization': 'Bearer ' + old['deviceToken']}
    assert client.post('/api/v1/payment-listener/heartbeat', headers=old_headers).status_code == 200
    assert client.post('/api/v1/payment-listener/events', headers=old_headers, json={
        'eventId': 'e' * 32, 'channel': 1, 'amountCents': 100}).status_code == 200
    new = client.post(endpoint).json()['data']
    new_headers = {'Authorization': 'Bearer ' + new['deviceToken']}
    assert new['deviceId'] != old['deviceId']
    assert client.post('/api/v1/payment-listener/heartbeat', headers=old_headers).status_code == 401
    assert client.post('/api/v1/payment-listener/heartbeat', headers=new_headers).status_code == 200
    assert db.query_one('SELECT device_id FROM payment_listener_events')['device_id'] == old['deviceId']
    assert db.query_one("SELECT count(*) AS n FROM payment_listener_audit WHERE action='device_authorized_or_replaced'")['n'] == 2
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['deviceId'] == new['deviceId']
    who['store_id'] = 'another_store'
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['state'] == 'unpaired'


def test_status_offline_after_disconnect_and_expired_heartbeat(env):
    client, _, _ = env
    result = client.post('/api/v1/merchant/payment-listener/authorize').json()['data']
    headers = {'Authorization': 'Bearer ' + result['deviceToken']}
    assert client.post('/api/v1/payment-listener/heartbeat', headers=headers).status_code == 200
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['state'] == 'online'
    db.execute("UPDATE payment_listener_devices SET last_heartbeat='2000-01-01T00:00:00Z'")
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['state'] == 'offline'
    assert client.post('/api/v1/payment-listener/heartbeat', headers=headers).status_code == 200
    assert client.post('/api/v1/payment-listener/disconnect', headers=headers).status_code == 200
    assert client.get('/api/v1/merchant/payment-listener/status').json()['data']['state'] == 'offline'
    assert client.post('/api/v1/payment-listener/events', headers=headers, json={
        'eventId': 'f' * 32, 'channel': 1, 'amountCents': 100}).status_code == 409

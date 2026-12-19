import hashlib
import json
import os
import sqlite3
import time
import base64
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from somnia import db
from somnia.main import app
from somnia.seed import seed
from somnia.vmq_protocol import cents_to_yuan


@pytest.fixture
def env(monkeypatch):
    for key, value in {'STORE_ID': 's01', 'BASE_URL': 'http://vmq', 'CALLBACK_BASE_URL': 'http://somnia',
                       'ACCOUNT_ID': 'pilot', 'SECRET': 'key', 'ADMIN_USER': 'admin', 'ADMIN_PASSWORD': 'password',
                       'WECHAT_SHA256': hashlib.sha256(b'wxp://code').hexdigest(), 'ALIPAY_SHA256': hashlib.sha256(b'ali').hexdigest()}.items():
        monkeypatch.setenv('SOMNIA_VMQ_' + key, value)
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    from somnia import payment_listener_inbox
    from somnia.routers import payment_listener
    db._conn.executescript(db.SCHEMA + payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
    seed()
    from somnia.utils import now_iso
    db.execute("INSERT INTO payment_listener_devices (store_id,device_id,token_hash,paired_at,paired_by,last_heartbeat,vmq_heartbeat,connected) VALUES ('s01','dev','hash',?,'manager',?,?,1)", (now_iso(), now_iso(), now_iso()))
    class FakeVmq:
        created = []
        remote_state = 1
        online = True
        def __init__(self, *_): pass
        def state(self): return {'state': '1' if self.online else '0', 'lastheart': str(int(time.time() * 1000))}
        def create(self, ident, channel, cents, notify):
            self.created.append(ident)
            return {'payId': ident, 'orderId': 'remote', 'payType': channel, 'price': cents_to_yuan(cents),
                    'reallyPrice': cents_to_yuan(cents), 'payUrl': 'wxp://code', 'isAuto': 1, 'state': 0,
                    'date': int(time.time() * 1000), 'timeOut': 5}
        def order(self, ident):
            row = db.query_one('SELECT * FROM table_checkouts WHERE external_order_id=?', (ident,))
            price = cents_to_yuan(row['total_cents'])
            return {'payId': row['id'], 'orderId': ident, 'payType': row['channel'], 'price': price, 'reallyPrice': price, 'state': self.remote_state}
        def close(self, ident):
            type(self).remote_state = -1
    monkeypatch.setattr('somnia.routers.merchant_checkout.VmqClient', FakeVmq)
    monkeypatch.setattr('somnia.routers.payment_listener.VmqClient', FakeVmq)
    with TestClient(app) as client:
        def login(user, password):
            token = client.post('/api/v1/auth/merchant/login', json={'username': user, 'password': password}).json()['data']['accessToken']
            return {'Authorization': 'Bearer ' + token}
        manager = login('manager', 'manager123')
        yield client, manager, FakeVmq
    db._conn.close()
    db._conn = previous


def provision_test_settings(config):
    """Seed the deployed configuration for checkout-only regression tests."""
    for key, field in (('BASE_URL', 'baseUrl'), ('CALLBACK_BASE_URL', 'callbackBaseUrl'), ('ACCOUNT_ID', 'accountId'), ('SECRET', 'secret')):
        os.environ['SOMNIA_VMQ_' + key] = config[field]
    db.execute("INSERT OR REPLACE INTO vmq_settings (store_id,base_url,callback_base_url,account_id,secret,wechat_enabled,alipay_enabled,updated_at) VALUES ('s01',?,?,?,?,?,?,?)",
               (config['baseUrl'], config['callbackBaseUrl'], config['accountId'], config['secret'], int(config.get('wechatEnabled', False)), int(config.get('alipayEnabled', False)), 'test'))

def test_vmq_state_reports_listener_health(env, monkeypatch):
    client, manager, fake = env
    url = '/api/v1/merchant/vmq/state'
    assert client.get(url).status_code == 401
    monkeypatch.delenv('SOMNIA_VMQ_SECRET')
    assert client.get(url, headers=manager).json()['data']['online'] is False
    provision_test_settings({'baseUrl': 'http://vmq.local', 'callbackBaseUrl': 'http://somnia.local',
                             'accountId': 'pilot', 'secret': 'private-key'})
    assert client.get(url, headers=manager).json()['data'] == {'online': True, 'message': '监听在线'}
    fake.online = False
    assert client.get(url, headers=manager).json()['data']['online'] is False


def test_checkout_flow_and_unsigned_or_unpaid_callbacks(env):
    client, manager, fake = env
    config = {'baseUrl': 'http://vmq.local', 'callbackBaseUrl': 'http://somnia.local', 'accountId': 'pilot', 'secret': 'private-key', 'wechatEnabled': True}
    assert client.put('/api/v1/merchant/vmq/settings', headers=manager, json=config).status_code == 409
    provision_test_settings(config)
    db.execute("UPDATE vmq_settings SET wechat_verified=1,wechat_digest=? WHERE store_id='s01'", (hashlib.sha256(b'wxp://code').hexdigest(),))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    assert client.post('/api/v1/merchant/service-calls/' + call['id'] + '/resolve', headers=manager).status_code == 409
    preview = client.get('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager).json()['data']
    assert preview['totalCents'] == order['amount']['total']
    path = '/api/v1/merchant/service-calls/' + call['id'] + '/checkout'
    result = client.post(path, headers=manager, json={'channel': 1}).json()['data']
    assert result['state'] == 'waiting' and 'payUrl' not in result
    qr_path = '/api/v1/merchant/checkouts/' + result['id'] + '/qr'
    assert '<svg' in client.get(qr_path, headers=manager).json()['data']['svg']
    fake.online = False
    assert client.get(qr_path, headers=manager).status_code == 409
    fake.online = True
    assert client.get('/api/v1/merchant/stats/summary', headers=manager).json()['data']['revenue'] == 0
    assert client.post(path, headers=manager, json={'channel': 1}).json()['data']['id'] == result['id']
    assert len(fake.created) == 1
    amount = cents_to_yuan(result['totalCents'])
    fields = {'payId': result['id'], 'param': result['id'], 'type': '1', 'price': amount, 'reallyPrice': amount}
    fields['sign'] = hashlib.md5((''.join(fields.values()) + 'private-key').encode()).hexdigest()
    fake.remote_state = 0
    assert client.get('/api/v1/vmq/notify/s01', params=fields).text == 'error'
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at'] is None
    incident = client.get('/api/v1/merchant/vmq/incidents', headers=manager).json()['data']['list'][0]
    incident_path = '/api/v1/merchant/vmq/incidents/%d/resolve' % incident['id']
    assert client.post(incident_path, headers=manager, json={'reason': '尚未到账'}).json()['data']['resolution'] == '尚未到账'
    assert db.query_one('SELECT amount_reserved FROM table_checkouts WHERE id=?', (result['id'],))['amount_reserved'] == 1
    fake.remote_state = 1
    assert client.get('/api/v1/vmq/notify/s01', params=fields).text == 'success'
    assert client.get('/api/v1/vmq/notify/s01', params=fields).text == 'success'
    saved_order = db.query_one('SELECT paid_at,status FROM orders WHERE id=?', (order['orderId'],))
    assert saved_order['paid_at'] and saved_order['status'] == 'pending_accept'
    assert client.get('/api/v1/merchant/stats/summary', headers=manager).json()['data']['revenue'] == result['totalCents']
    assert db.query_one("SELECT COUNT(*) AS n FROM checkout_audit WHERE event='confirmed_automatic'")['n'] == 1


def test_timeout_hides_qr_and_keeps_amount_reserved(env):
    client, manager, _ = env
    provision_test_settings({'baseUrl': 'http://vmq', 'callbackBaseUrl': 'http://somnia', 'accountId': 'pilot', 'secret': 'key', 'wechatEnabled': True})
    db.execute("UPDATE vmq_settings SET wechat_verified=1,wechat_digest=? WHERE store_id='s01'", (hashlib.sha256(b'wxp://code').hexdigest(),))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    result = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    db.execute("UPDATE table_checkouts SET external_expires_at='2000-01-01T00:00:00Z' WHERE id=?", (result['id'],))
    updated = client.get('/api/v1/merchant/checkouts/' + result['id'], headers=manager).json()['data']
    assert updated['state'] == 'review' and 'payUrl' not in updated
    assert db.query_one('SELECT amount_reserved FROM table_checkouts WHERE id=?', (result['id'],))['amount_reserved'] == 1


def test_safe_closure_requires_remote_proof_and_manager_reconciliation(env):
    client, manager, fake = env
    provision_test_settings({'baseUrl': 'http://vmq', 'callbackBaseUrl': 'http://somnia', 'accountId': 'pilot', 'secret': 'key', 'wechatEnabled': True})
    db.execute("UPDATE vmq_settings SET wechat_verified=1,wechat_digest=? WHERE store_id='s01'", (hashlib.sha256(b'wxp://code').hexdigest(),))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    result = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    root = '/api/v1/merchant/checkouts/' + result['id']
    assert client.post(root + '/reconcile-closed', headers=manager, json={'reason': '已核对', 'isolated': True}).status_code == 409
    fake.remote_state = 0
    closed = client.post(root + '/close', headers=manager, json={}).json()['data']
    assert closed['state'] == 'review' and closed['externalClosedAt'] and 'payUrl' not in closed
    assert client.post('/api/v1/orders/' + order['orderId'] + '/cancel', headers=customer).status_code == 409
    body = {'reason': '核对无到账，原码已停用隔离', 'isolated': True}
    assert client.post(root + '/reconcile-closed', headers=manager, json={'reason': '核对', 'isolated': False}).status_code == 400
    reconciled = client.post(root + '/reconcile-closed', headers=manager, json=body).json()['data']
    assert reconciled['state'] == 'closed' and reconciled['isolationConfirmedAt']
    assert db.query_one('SELECT amount_reserved FROM table_checkouts WHERE id=?', (result['id'],))['amount_reserved'] == 0
    assert db.query_one("SELECT account_id FROM retired_payment_accounts WHERE account_id='pilot' AND channel=1")
    from somnia import checkout
    from somnia.errors import ApiError
    with pytest.raises(ApiError):
        checkout.reserve('s01', call['id'], 'pilot', 1, 'staff')
    assert client.post('/api/v1/orders/' + order['orderId'] + '/cancel', headers=customer).status_code == 200
    assert db.query_one('SELECT status FROM service_calls WHERE id=?', (call['id'],))['status'] == 'pending'
    audit = client.get(root + '/audit', headers=manager).json()['data']['list']
    assert any(entry['event'] == 'account_reconciled_and_isolated' and entry['detail'] == body['reason'] for entry in audit)


def test_unconfirmed_remote_close_keeps_order_locked(env):
    client, manager, fake = env
    provision_test_settings({'baseUrl': 'http://vmq', 'callbackBaseUrl': 'http://somnia', 'accountId': 'pilot', 'secret': 'key', 'wechatEnabled': True})
    db.execute("UPDATE vmq_settings SET wechat_verified=1,wechat_digest=? WHERE store_id='s01'", (hashlib.sha256(b'wxp://code').hexdigest(),))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    result = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    fake.remote_state = 1
    closed = client.post('/api/v1/merchant/checkouts/' + result['id'] + '/close', headers=manager, json={}).json()['data']
    assert closed['state'] == 'review' and closed['externalClosedAt'] is None
    assert client.post('/api/v1/orders/' + order['orderId'] + '/cancel', headers=customer).status_code == 409
    assert client.post('/api/v1/merchant/checkouts/' + result['id'] + '/reconcile-closed', headers=manager, json={'reason': '核对', 'isolated': True}).status_code == 409


def test_callback_without_settings_is_recorded_for_manager(env):
    client, manager, _ = env
    assert client.get('/api/v1/vmq/notify/s01').text == 'error'
    incidents = client.get('/api/v1/merchant/vmq/incidents', headers=manager).json()['data']['list']
    assert incidents[0]['kind'] == 'callback_without_configuration'


def test_vmq_bill_call_cannot_be_resolved_by_switching_mode(env):
    client, manager, _ = env
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    assert call['checkoutRequired']
    db.execute("UPDATE stores SET payment_mode='offline' WHERE id='s01'")
    response = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/resolve', headers=manager)
    assert response.status_code == 409
    assert db.query_one('SELECT status FROM service_calls WHERE id=?', (call['id'],))['status'] == 'pending'


def test_two_concurrent_requests_create_only_one_external_order(env):
    client, manager, fake = env
    provision_test_settings({'baseUrl': 'http://vmq', 'callbackBaseUrl': 'http://somnia', 'accountId': 'pilot', 'secret': 'key', 'wechatEnabled': True})
    db.execute("UPDATE vmq_settings SET wechat_verified=1,wechat_digest=? WHERE store_id='s01'", (hashlib.sha256(b'wxp://code').hexdigest(),))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    path = '/api/v1/merchant/service-calls/' + call['id'] + '/checkout'
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda headers: client.post(path, headers=headers, json={'channel': 1}), (manager, manager)))
    assert all(response.status_code == 200 for response in responses)
    assert responses[0].json()['data']['id'] == responses[1].json()['data']['id']
    assert len(fake.created) == 1


def test_lost_callback_requires_manual_account_verification(env):
    client, manager, fake = env
    provision_test_settings({'baseUrl': 'http://vmq', 'callbackBaseUrl': 'http://somnia', 'accountId': 'pilot', 'secret': 'key', 'wechatEnabled': True})
    db.execute("UPDATE vmq_settings SET wechat_verified=1,wechat_digest=? WHERE store_id='s01'", (hashlib.sha256(b'wxp://code').hexdigest(),))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    created = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    fake.remote_state = 2  # Vmq recorded payment but callback failed.
    path = '/api/v1/merchant/checkouts/' + created['id']
    checked = client.post(path + '/check-remote', headers=manager).json()['data']
    assert checked['state'] == 'review'
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at'] is None
    assert client.get('/api/v1/merchant/stats/summary', headers=manager).json()['data']['revenue'] == 0
    confirmed = client.post(path + '/confirm', headers=manager, json={}).json()['data']
    assert confirmed['state'] == 'paid' and confirmed['confirmationSource'] == 'manual'
    audit = client.get(path + '/audit', headers=manager).json()['data']['list']
    assert any(entry['event'] == 'confirmed_manual' and entry['detail'] == '商家手动核对到账' for entry in audit)
    assert client.get('/api/v1/merchant/stats/summary', headers=manager).json()['data']['revenue'] == created['totalCents']


def _provision_table_channels():
    """F-M014：为桌台直发结算配置两渠道均已核验的试点环境。
    夹具 FakeVmq 对所有渠道返回 payUrl='wxp://code'，故两渠道部署摘要需与其一致。"""
    provision_test_settings({'baseUrl': 'http://vmq', 'callbackBaseUrl': 'http://somnia', 'accountId': 'pilot',
                             'secret': 'private-key', 'wechatEnabled': True, 'alipayEnabled': True})
    shared_digest = hashlib.sha256(b'wxp://code').hexdigest()
    os.environ['SOMNIA_VMQ_ALIPAY_SHA256'] = shared_digest
    db.execute("UPDATE vmq_settings SET wechat_verified=1,alipay_verified=1,wechat_digest=?,alipay_digest=? WHERE store_id='s01'",
               (shared_digest, shared_digest))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")


def test_table_direct_checkout_flow_and_paid_event(env):
    client, manager, fake = env
    _provision_table_channels()
    db.execute("UPDATE vmq_settings SET wechat_image=?,alipay_image=? WHERE store_id='s01'",
               (b'\x89PNG\r\n\x1a\nfake-image', b'\xff\xd8\xffalipay'))
    tables = client.get('/api/v1/merchant/tables', headers=manager).json()['data']['list']
    table = next(t for t in tables if t['tableCode'] == 't-a1b2c3')
    assert table['hasActiveSession'] is False
    path = '/api/v1/merchant/tables/' + table['id'] + '/checkout'
    # 无活跃会话：预览与发起都给明确原因，不创建结算单
    assert client.get(path, headers=manager).status_code == 409
    assert client.post(path, headers=manager, json={'channel': 1}).status_code == 409
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    for action in ('accept', 'complete'):
        assert client.post('/api/v1/merchant/orders/' + order['orderId'] + '/' + action, headers=manager).status_code == 200
    release = '/api/v1/merchant/tables/' + table['id'] + '/release'
    assert client.post(release, headers=manager).status_code == 409
    table_path = '/api/v1/merchant/tables/' + table['id']
    assert client.delete(table_path, headers=manager).status_code == 409
    for enabled in (False, True):
        assert client.put(table_path, headers=manager, json={'enabled': enabled}).status_code == 200
    current = next(t for t in client.get('/api/v1/merchant/tables?status=dining', headers=manager).json()['data']['list'] if t['id'] == table['id'])
    assert current['hasActiveSession'] and current['openOrderCount'] == 1
    preview = client.get(path, headers=manager).json()['data']
    assert preview['checkout'] is None and preview['channels'] == [1, 2] and preview['tableName']
    assert [o['orderId'] for o in preview['orders']] == [order['orderId']] and preview['totalCents'] == order['amount']['total']
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    created = client.post(path, headers=manager, json={'channel': 2}).json()['data']
    assert created['state'] == 'waiting' and 'payUrl' not in created
    assert created['callId'] == '' and db.query_one('SELECT call_id FROM table_checkouts WHERE id=?', (created['id'],))['call_id'] == ''
    assert client.post(path, headers=manager, json={'channel': 2}).json()['data']['id'] == created['id']
    assert len(fake.created) == 1
    assert client.get(path, headers=manager).json()['data']['checkout']['id'] == created['id']
    image = client.get('/api/v1/merchant/checkouts/' + created['id'] + '/code-image', headers=manager).json()['data']
    assert image['mime'] == 'image/jpeg' and base64.b64encode(b'\xff\xd8\xffalipay').decode() in image['image']
    # 顾客付款，签名回调 + 外部已付款核验通过后自动入账并写入 checkout.paid 事件
    amount = cents_to_yuan(created['totalCents'])
    fields = {'payId': created['id'], 'param': created['id'], 'type': '2', 'price': amount, 'reallyPrice': amount}
    fields['sign'] = hashlib.md5((''.join(fields.values()) + 'private-key').encode()).hexdigest()
    assert client.get('/api/v1/vmq/notify/s01', params=fields).text == 'success'
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at']
    # 结清后空桌，桌台直发也应同步处理同桌的结账呼叫。
    assert db.query_one('SELECT status FROM dining_tables WHERE id=?', (table['id'],))['status'] == 'free'
    assert db.query_one("SELECT status FROM service_calls WHERE id=?", (call['id'],))['status'] == 'resolved'
    event = db.query_one("SELECT payload_json FROM events WHERE type='checkout.paid' AND store_id='s01'")
    payload = json.loads(event['payload_json'])
    assert payload['checkoutId'] == created['id'] and payload['tableId'] == table['id']
    assert payload['totalCents'] == 500 and payload['channel'] == 2 and payload['source'] == 'automatic'
    assert db.query_one("SELECT COUNT(*) AS n FROM events WHERE type='checkout.paid'")['n'] == 1


def test_table_direct_switch_channel_requires_verified_closure(env):
    client, manager, fake = env
    _provision_table_channels()
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    table_id = db.query_one("SELECT id FROM dining_tables WHERE table_code='t-a1b2c3'")['id']
    path = '/api/v1/merchant/tables/' + table_id + '/checkout'
    first = client.post(path, headers=manager, json={'channel': 1}).json()['data']
    assert first['channel'] == 1 and first['state'] == 'waiting'
    # 关闭结果未知：外部支付单仍可能支付，不能重建替代单
    fake.remote_state = 1
    unknown = client.post('/api/v1/merchant/checkouts/' + first['id'] + '/close', headers=manager, json={}).json()['data']
    assert unknown['state'] == 'review' and unknown['externalClosedAt'] is None
    blocked = client.post(path, headers=manager, json={'channel': 2})
    assert blocked.status_code == 200 and blocked.json()['data']['id'] == first['id']
    # 确认外部支付单关闭后允许以另一渠道重建
    fake.remote_state = 0
    closed = client.post('/api/v1/merchant/checkouts/' + first['id'] + '/close', headers=manager, json={}).json()['data']
    assert closed['state'] == 'review' and closed['externalClosedAt']
    second_response = client.post(path, headers=manager, json={'channel': 2})
    assert second_response.status_code == 200, second_response.json()
    second = second_response.json()['data']
    assert second['id'] != first['id'] and second['channel'] == 2 and second['state'] == 'waiting'
    active = db.query_all("SELECT id FROM table_checkouts WHERE store_id='s01' AND state IN ('creating','waiting')")
    assert [row['id'] for row in active] == [second['id']]


def test_table_checkout_rejected_for_test_store(env):
    client, manager, _ = env
    tester_token = client.post('/api/v1/auth/merchant/login', json={'username': 'test', 'password': 'test123?'}).json()['data']['accessToken']
    headers = {'Authorization': 'Bearer ' + tester_token}
    tables = client.get('/api/v1/merchant/tables', headers=headers).json()['data']['list']
    assert tables and all(table['hasActiveSession'] in (True, False) for table in tables)
    path = '/api/v1/merchant/tables/' + tables[0]['id'] + '/checkout'
    assert client.get(path, headers=headers).status_code == 403
    assert client.post(path, headers=headers, json={'channel': 1}).status_code == 403
    assert client.get(path, headers=headers).json()['message'] == '测试门店禁止真实收款'


def _table_id(client, manager, code='t-a1b2c3'):
    tables = client.get('/api/v1/merchant/tables', headers=manager).json()['data']['list']
    return next(t for t in tables if t['tableCode'] == code)['id']


def test_cross_session_orders_settle_by_table(env):
    """backend-0003：顾客重新扫码产生新会话后，旧会话订单仍能被同桌结算聚合
    （旧行为按「最近一个未撤销会话」过滤，旧会话订单对结算永久不可见）。"""
    client, manager, _ = env
    _provision_table_channels()
    token_a = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    order_a = client.post('/api/v1/orders', headers={'Authorization': 'Bearer ' + token_a},
                          json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    token_b = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    assert token_b != token_a
    customer_b = {'Authorization': 'Bearer ' + token_b}
    order_b = client.post('/api/v1/orders', headers=customer_b,
                          json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-mid', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    table_id = _table_id(client, manager)
    path = '/api/v1/merchant/tables/' + table_id + '/checkout'
    # 桌台直发预览聚合两个会话的订单
    preview = client.get(path, headers=manager).json()['data']
    assert sorted(o['orderId'] for o in preview['orders']) == sorted([order_a['orderId'], order_b['orderId']])
    assert preview['totalCents'] == order_a['amount']['total'] + order_b['amount']['total']
    # 新会话发起的结账呼叫同样聚合旧会话订单，快照锁定两笔
    call = client.post('/api/v1/service-calls', headers=customer_b, json={'kind': 'bill'}).json()['data']
    assert call['checkoutRequired']
    call_preview = client.get('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager).json()['data']
    assert sorted(o['orderId'] for o in call_preview['orders']) == sorted([order_a['orderId'], order_b['orderId']])
    created = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    locked = sorted(row['order_id'] for row in db.query_all('SELECT order_id FROM checkout_orders WHERE checkout_id=?', (created['id'],)))
    assert locked == sorted([order_a['orderId'], order_b['orderId']])


def test_one_live_checkout_per_table(env):
    """backend-0003：同桌只允许一张活跃结算单——呼叫发起后，桌台直发入口返回同一张
    结算单，不产生第二张、不重复锁定订单；触发会话仍记录在结算单上供审计。"""
    client, manager, fake = env
    _provision_table_channels()
    token_a = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer_a = {'Authorization': 'Bearer ' + token_a}
    client.post('/api/v1/orders', headers=customer_a,
                json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    call = client.post('/api/v1/service-calls', headers=customer_a, json={'kind': 'bill'}).json()['data']
    created = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    assert created['state'] == 'waiting'
    table_id = _table_id(client, manager)
    direct = client.post('/api/v1/merchant/tables/' + table_id + '/checkout', headers=manager, json={'channel': 2}).json()['data']
    assert direct['id'] == created['id']
    assert len(fake.created) == 1
    assert db.query_one("SELECT COUNT(*) AS n FROM table_checkouts WHERE store_id='s01' AND state IN ('creating','waiting')")['n'] == 1
    assert db.query_one('SELECT session_id FROM table_checkouts WHERE id=?', (created['id'],))['session_id'] == \
        db.query_one('SELECT session_id FROM service_calls WHERE id=?', (call['id'],))['session_id']


def test_checkout_preview_hints(env):
    """backend-0003：无可结算订单时预览返回结构化原因，而不是笼统的"没有订单"。"""
    client, manager, _ = env
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    # 门店为到店付模式：堂食未收款单为 legacy 归属，另有未处理打包单
    client.post('/api/v1/orders', headers=customer,
                json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}], 'diningType': 'dine_in'})
    client.post('/api/v1/orders', headers=customer,
                json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-mid', 'quantity': 1, 'confirmedPrice': 500}], 'diningType': 'takeaway'})
    table_id = _table_id(client, manager)
    preview = client.get('/api/v1/merchant/tables/' + table_id + '/checkout', headers=manager).json()['data']
    assert preview['orders'] == []
    assert any('历史订单' in hint for hint in preview['hints'])
    assert any('打包自取' in hint for hint in preview['hints'])
    # 有会话但无任何未收款订单的桌台
    client.post('/api/v1/sessions', json={'tableCode': 't-d4e5f6'})
    other_id = _table_id(client, manager, 't-d4e5f6')
    empty = client.get('/api/v1/merchant/tables/' + other_id + '/checkout', headers=manager).json()['data']
    assert empty['orders'] == [] and any('没有未支付的堂食订单' in hint for hint in empty['hints'])


def test_enable_vmq_settlement_backfills_unpaid_legacy_orders(env):
    """backend-0003：门店启用桌台结算时补标存量未收款堂食单；已收款、已取消与
    打包单不回填；补标后旧订单可正常进入桌台结算。"""
    client, manager, _ = env
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    dine_in = client.post('/api/v1/orders', headers=customer,
                          json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}], 'diningType': 'dine_in'}).json()['data']
    takeaway = client.post('/api/v1/orders', headers=customer,
                           json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-mid', 'quantity': 1, 'confirmedPrice': 500}], 'diningType': 'takeaway'}).json()['data']
    cancelled = client.post('/api/v1/orders', headers=customer,
                            json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-hot', 'quantity': 1, 'confirmedPrice': 500}], 'diningType': 'dine_in'}).json()['data']
    assert client.post('/api/v1/orders/' + cancelled['orderId'] + '/cancel', headers=customer).status_code == 200
    table_id = _table_id(client, manager)
    path = '/api/v1/merchant/tables/' + table_id + '/checkout'
    assert client.get(path, headers=manager).json()['data']['orders'] == []
    from somnia import checkout
    with db.write() as conn:
        assert checkout.enable_vmq_settlement(conn, 's01') == 1
    origins = {row['id']: row['payment_origin'] for row in db.query_all('SELECT id, payment_origin FROM orders')}
    assert origins[dine_in['orderId']] == 'vmq'
    assert origins[takeaway['orderId']] == 'legacy'
    assert origins[cancelled['orderId']] == 'legacy'
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    preview = client.get(path, headers=manager).json()['data']
    assert [o['orderId'] for o in preview['orders']] == [dine_in['orderId']] and not preview['hints']


def test_call_entry_checkout_serves_stored_code_image(env):
    """变更 014：呼叫入口的等待态结算单同样返回商家留存收款码图片（不再限定桌台直发），
    前端统一优先展示商家自己的码。"""
    client, manager, _ = env
    _provision_table_channels()
    db.execute("UPDATE vmq_settings SET wechat_image=? WHERE store_id='s01'", (b'\x89PNG\r\n\x1a\nfake-image',))
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    client.post('/api/v1/orders', headers=customer,
                json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    created = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    assert created['state'] == 'waiting' and created['callId'] == call['id']
    assert client.post('/api/v1/merchant/tables/' + _table_id(client, manager) + '/release', headers=manager).status_code == 409
    image = client.get('/api/v1/merchant/checkouts/' + created['id'] + '/code-image', headers=manager).json()['data']
    assert image['mime'] == 'image/png' and base64.b64encode(b'\x89PNG\r\n\x1a\nfake-image').decode() in image['image']


def test_stale_review_checkout_auto_probe_reopens_table(env):
    """变更 014：外部支付单超时的 review 结算单占用「每桌一张活跃结算单」约束且页面
    （变更 013）无关闭入口；结算读取接口自动核对远端支付单——已关闭则解锁并回到发起
    收款预览、允许重建，仍待付则保持锁定；创建结果未知单（无外部单号）不自动处理。"""
    client, manager, fake = env
    _provision_table_channels()
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer,
                        json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    created = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    db.execute("UPDATE table_checkouts SET external_expires_at='2000-01-01T00:00:00Z' WHERE id=?", (created['id'],))
    assert client.get('/api/v1/merchant/checkouts/' + created['id'], headers=manager).json()['data']['state'] == 'review'
    table_id = _table_id(client, manager)
    path = '/api/v1/merchant/tables/' + table_id + '/checkout'
    # 远端支付单仍在等待：保持锁定，预览返回同一张结算单
    fake.remote_state = 0
    preview = client.get(path, headers=manager).json()['data']
    assert preview['checkout']['id'] == created['id']
    assert db.query_one('SELECT external_closed_at FROM table_checkouts WHERE id=?', (created['id'],))['external_closed_at'] is None
    # 创建结果未知单（无外部单号）不做自动核对
    db.execute('UPDATE table_checkouts SET external_order_id=NULL WHERE id=?', (created['id'],))
    fake.remote_state = -1
    preview = client.get(path, headers=manager).json()['data']
    assert preview['checkout']['id'] == created['id']
    assert db.query_one('SELECT external_closed_at FROM table_checkouts WHERE id=?', (created['id'],))['external_closed_at'] is None
    # 恢复外部单号且远端已关闭：自动解锁并回到发起收款预览
    db.execute("UPDATE table_checkouts SET external_order_id='remote' WHERE id=?", (created['id'],))
    preview = client.get(path, headers=manager).json()['data']
    assert preview['checkout'] is None and [o['orderId'] for o in preview['orders']] == [order['orderId']]
    assert db.query_one('SELECT external_closed_at FROM table_checkouts WHERE id=?', (created['id'],))['external_closed_at']
    assert db.query_one("SELECT COUNT(*) AS n FROM checkout_incidents WHERE checkout_id=? AND kind='remote_closed'", (created['id'],))['n'] == 1
    # 解锁后可重建结算单，旧单快照锁释放
    rebuilt = client.post(path, headers=manager, json={'channel': 1}).json()['data']
    assert rebuilt['id'] != created['id'] and rebuilt['state'] == 'waiting'
    assert db.query_one("SELECT locked FROM checkout_orders WHERE checkout_id=? AND order_id=?", (created['id'], order['orderId']))['locked'] == 0


def test_call_path_replacement_after_verified_closure(env):
    """backend-0003 回归：已核验关闭的结算单不再阻塞该桌的呼叫路径——新的结账呼叫
    可以创建替代结算单，旧单快照锁释放、行保留 review 供核对。"""
    client, manager, fake = env
    _provision_table_channels()
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer,
                        json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    table_id = _table_id(client, manager)
    first_call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    first = client.post('/api/v1/merchant/service-calls/' + first_call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    assert first['state'] == 'waiting'
    fake.remote_state = 0
    closed = client.post('/api/v1/merchant/checkouts/' + first['id'] + '/close', headers=manager, json={}).json()['data']
    assert closed['state'] == 'review' and closed['externalClosedAt']
    import time
    time.sleep(61)  # 避开同桌 60 秒结账呼叫冷却
    second_call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    preview = client.get('/api/v1/merchant/service-calls/' + second_call['id'] + '/checkout', headers=manager).json()['data']
    assert preview['checkout'] is None and [o['orderId'] for o in preview['orders']] == [order['orderId']]
    second = client.post('/api/v1/merchant/service-calls/' + second_call['id'] + '/checkout', headers=manager, json={'channel': 1}).json()['data']
    assert second['id'] != first['id'] and second['state'] == 'waiting' and second['channel'] == 1
    assert db.query_one("SELECT COUNT(*) AS n FROM checkout_orders WHERE checkout_id=? AND locked=1", (second['id'],))['n'] == 1
    old_row = db.query_one("SELECT locked FROM checkout_orders WHERE checkout_id=? AND order_id=?", (first['id'], order['orderId']))
    assert old_row and old_row['locked'] == 0
    assert db.query_one("SELECT amount_reserved FROM table_checkouts WHERE id=?", (first['id'],))['amount_reserved'] == 0
    assert db.query_one("SELECT amount_reserved FROM table_checkouts WHERE id=?", (second['id'],))['amount_reserved'] == 1


def test_first_call_preview_recovers_expired_waiting_checkout(env):
    client, manager, fake = env
    _provision_table_channels()
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    order = client.post('/api/v1/orders', headers=customer,
                        json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    path = '/api/v1/merchant/service-calls/' + call['id'] + '/checkout'
    created = client.post(path, headers=manager, json={'channel': 1}).json()['data']
    db.execute("UPDATE table_checkouts SET external_expires_at='2000-01-01' WHERE id=?", (created['id'],))
    fake.remote_state = -1
    preview = client.get(path, headers=manager).json()['data']
    assert preview['checkout'] is None and preview['orders'][0]['orderId'] == order['orderId']
    assert client.post(path, headers=manager, json={'channel': 1}).json()['data']['state'] == 'waiting'

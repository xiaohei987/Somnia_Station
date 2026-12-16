import base64
import hashlib

from test_checkout_api import env
from somnia import db
from somnia.vmq_client import VmqSyncUncertain, VmqCodeMismatch


def test_simple_codes_lifecycle_and_uncertain_recovery(env, monkeypatch):
    client, manager, fake = env
    values = {'STORE_ID': 's01', 'BASE_URL': 'http://vmq', 'CALLBACK_BASE_URL': 'http://somnia',
              'ACCOUNT_ID': 'verified-account', 'SECRET': 'secret', 'ADMIN_USER': 'admin', 'ADMIN_PASSWORD': 'password',
              'WECHAT_SHA256': hashlib.sha256(b'wx-code').hexdigest(), 'ALIPAY_SHA256': hashlib.sha256(b'ali-code').hexdigest()}
    for key, value in values.items(): monkeypatch.setenv('SOMNIA_VMQ_' + key, value)
    class Admin:
        outcome = 'ok'
        def __init__(self, *_): pass
        def sync_codes(self, user, password, wx, ali, digests):
            assert (user, password) == ('admin', 'password')
            if self.outcome == 'unknown': raise VmqSyncUncertain()
            if self.outcome == 'invalid': raise VmqCodeMismatch()
            return {'wechat': 'wx-code', 'alipay': 'ali-code'}
    monkeypatch.setattr('somnia.routers.merchant_checkout.VmqAdmin', Admin)
    path = '/api/v1/merchant/payment-codes'
    codes = {'wechatImage': base64.b64encode(b'wx').decode(), 'alipayImage': base64.b64encode(b'ali').decode()}
    assert client.put(path, headers=manager, json={}).status_code == 400
    result = client.put(path, headers=manager, json=codes)
    assert result.status_code == 200 and result.json()['data']['paymentMode'] == 'vmq'
    assert all(x not in result.text for x in ('secret', 'password', 'verified-account'))
    assert client.get(path, headers=manager).json()['data']['wechatVerified']
    assert client.put(path, headers=manager, json={'wechatImage': codes['wechatImage']}).status_code == 200
    fake.online = False
    assert client.put(path, headers=manager, json={}).status_code == 409
    assert not client.get(path, headers=manager).json()['data']['wechatVerified']
    fake.online = True
    assert client.put(path, headers=manager, json={}).status_code == 200
    Admin.outcome = 'unknown'
    assert client.put(path, headers=manager, json={'wechatImage': codes['wechatImage']}).status_code == 409
    status = client.get(path, headers=manager).json()['data']
    assert status['reconciliationRequired'] and not status['wechatVerified'] and not status['alipayVerified']
    assert client.put(path, headers=manager, json=codes).status_code == 409
    assert client.put('/api/v1/merchant/vmq/settings', headers=manager, json={'baseUrl': 'http://x', 'callbackBaseUrl': 'http://y', 'accountId': 'new', 'secret': 'x'}).status_code == 409
    assert 'verified-account' not in client.get('/api/v1/merchant/vmq/settings', headers=manager).text


def test_wechat_only_configuration_and_checkout(env, monkeypatch):
    client, manager, _ = env
    monkeypatch.delenv('SOMNIA_VMQ_ALIPAY_SHA256')
    calls = []
    class Admin:
        def __init__(self, *_): pass
        def sync_codes(self, user, password, wx, ali, digests):
            calls.append(digests)
            assert digests == (hashlib.sha256(b'wxp://code').hexdigest(), None)
    monkeypatch.setattr('somnia.routers.merchant_checkout.VmqAdmin', Admin)
    path = '/api/v1/merchant/payment-codes'
    image = base64.b64encode(b'wx-image').decode()
    assert client.put(path, headers=manager, json={'wechatImage': image}).json()['data'] == {
        'wechatVerified': True, 'alipayVerified': False, 'paymentMode': 'vmq'}
    assert client.put(path, headers=manager, json={}).status_code == 200
    assert client.get(path, headers=manager).json()['data']['alipayVerified'] is False
    customer = {'Authorization': 'Bearer ' + client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']}
    client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    table = client.get('/api/v1/merchant/tables', headers=manager).json()['data']['list'][0]
    checkout_path = '/api/v1/merchant/tables/' + table['id'] + '/checkout'
    assert client.get(checkout_path, headers=manager).json()['data']['channels'] == [1]
    assert client.post(checkout_path, headers=manager, json={'channel': 2}).status_code == 409
    item = client.post(checkout_path, headers=manager, json={'channel': 1}).json()['data']
    assert item['state'] == 'waiting'
    assert client.get('/api/v1/merchant/checkouts/' + item['id'] + '/code-image', headers=manager).json()['data']['image'] == image


def test_unverified_channel_upload_does_not_enable_payments(env, monkeypatch):
    client, manager, _ = env
    monkeypatch.delenv('SOMNIA_VMQ_ALIPAY_SHA256')
    result = client.put('/api/v1/merchant/payment-codes', headers=manager,
                        json={'alipayImage': base64.b64encode(b'ali').decode()})
    assert result.status_code == 409
    assert not db.query_one("SELECT 1 FROM vmq_settings WHERE store_id='s01'")


def test_deployment_required_and_retired_account_blocked(env, monkeypatch):
    client, manager, _ = env
    path = '/api/v1/merchant/payment-codes'
    monkeypatch.delenv('SOMNIA_VMQ_STORE_ID')
    assert client.put(path, headers=manager, json={}).status_code == 409
    values = {'STORE_ID': 's01', 'BASE_URL': 'http://vmq', 'CALLBACK_BASE_URL': 'http://somnia', 'ACCOUNT_ID': 'pilot',
              'SECRET': 'key', 'ADMIN_USER': 'admin', 'ADMIN_PASSWORD': 'pass', 'WECHAT_SHA256': 'a'*64, 'ALIPAY_SHA256': 'b'*64}
    for key, value in values.items(): monkeypatch.setenv('SOMNIA_VMQ_' + key, value)
    db.execute("INSERT INTO retired_payment_accounts VALUES ('pilot',1,'now','manager','isolated')")
    data = {'wechatImage': base64.b64encode(b'wx').decode(), 'alipayImage': base64.b64encode(b'ali').decode()}
    assert client.put(path, headers=manager, json=data).status_code == 409


def test_reserved_checkout_blocks_reconfiguration(env, monkeypatch):
    client, manager, _ = env
    digest = lambda v: hashlib.sha256(v.encode()).hexdigest()
    values = {'STORE_ID': 's01', 'BASE_URL': 'http://vmq', 'CALLBACK_BASE_URL': 'http://somnia', 'ACCOUNT_ID': 'pilot',
              'SECRET': 'key', 'ADMIN_USER': 'admin', 'ADMIN_PASSWORD': 'pass', 'WECHAT_SHA256': digest('wxp://code'), 'ALIPAY_SHA256': digest('ali')}
    for key, value in values.items(): monkeypatch.setenv('SOMNIA_VMQ_' + key, value)
    class Admin:
        def __init__(self, *_): pass
        def sync_codes(self, *_): return {'wechat': 'wxp://code', 'alipay': 'ali'}
    monkeypatch.setattr('somnia.routers.merchant_checkout.VmqAdmin', Admin)
    codes = {'wechatImage': base64.b64encode(b'wx').decode(), 'alipayImage': base64.b64encode(b'ali').decode()}
    path = '/api/v1/merchant/payment-codes'
    assert client.put(path, headers=manager, json=codes).status_code == 200
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    assert client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel': 1}).status_code == 200
    result = client.put(path, headers=manager, json=codes)
    assert result.status_code == 409 and '未释放' in result.json()['message']
    assert client.get(path, headers=manager).json()['data']['wechatVerified']


def test_upgrade_requires_trusted_deployment_for_legacy_qr(env, monkeypatch):
    from test_checkout_api import provision_test_settings
    client, manager, _ = env
    provision_test_settings({'baseUrl': 'http://vmq', 'callbackBaseUrl': 'http://somnia', 'accountId': 'pilot', 'secret': 'key', 'wechatEnabled': True})
    db.execute("UPDATE vmq_settings SET wechat_verified=1,wechat_digest=? WHERE store_id='s01'", (hashlib.sha256(b'wxp://code').hexdigest(),))
    db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
    token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
    customer = {'Authorization': 'Bearer ' + token}
    client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
    call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
    path = '/api/v1/merchant/service-calls/' + call['id'] + '/checkout'
    item = client.post(path, headers=manager, json={'channel': 1}).json()['data']
    monkeypatch.delenv('SOMNIA_VMQ_STORE_ID')
    assert not client.get('/api/v1/merchant/payment-codes', headers=manager).json()['data']['wechatVerified']
    assert client.get('/api/v1/merchant/checkouts/' + item['id'] + '/qr', headers=manager).status_code == 409
    assert db.query_one('SELECT amount_reserved FROM table_checkouts WHERE id=?', (item['id'],))['amount_reserved'] == 1

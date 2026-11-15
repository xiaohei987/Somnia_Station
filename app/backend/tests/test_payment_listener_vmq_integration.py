"""Opt-in integration against the pinned upstream Java WAR and isolated H2 memory DB."""
import os
import socket
import sqlite3
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from somnia import db, payment_listener_inbox, vmq_protocol
from somnia.deps import require_merchant
from somnia.main import app
from somnia.routers import payment_listener
from somnia.vmq_client import VmqAdmin, VmqClient, VmqError

WAR = os.environ.get('SOMNIA_TEST_VMQ_WAR')
pytestmark = pytest.mark.skipif(not WAR or not os.path.isfile(WAR), reason='set SOMNIA_TEST_VMQ_WAR to the pinned Vmq WAR')


def unused_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def test_isolated_real_vmq_heartbeat_callback_and_uncertain_result(monkeypatch):
    port = unused_port()
    base = 'http://127.0.0.1:%d' % port
    env = os.environ.copy()
    env.update(SERVER_ADDRESS='127.0.0.1', SERVER_PORT=str(port),
               SPRING_DATASOURCE_URL='jdbc:h2:mem:somnia_listener_test;DB_CLOSE_DELAY=-1',
               SPRING_JPA_SHOW_SQL='false')
    java = os.environ.get('SOMNIA_TEST_JAVA', 'java')
    process = subprocess.Popen([java, '-jar', WAR], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    events = []
    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            values = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            events.append(values)
            valid = vmq_protocol.verify_callback(values, 'integration-key')
            answer = b'success' if valid and values['payId'] == 'success-order' else b'error'
            self.send_response(200); self.end_headers(); self.wfile.write(answer)
        def log_message(self, *_): pass
    http = ThreadingHTTPServer(('127.0.0.1', 0), Callback)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    old = db._conn
    try:
        admin = VmqAdmin(base, 'placeholder')
        for _ in range(100):
            try:
                admin._post('/login', {'user': 'admin', 'pass': 'admin'})
                break
            except VmqError:
                if process.poll() is not None: pytest.fail('Vmq exited during startup')
                time.sleep(.2)
        else:
            pytest.fail('Vmq startup timed out')
        values = admin._post('/admin/getSettings')
        values.update({'key': 'integration-key', 'wxpay': 'wxp://isolated-test-code', 'zfbpay': 'alipay://isolated-test-code'})
        fields = {k: values[k] for k in ('user','pass','notifyUrl','returnUrl','key','wxpay','zfbpay','close','payQf')}
        admin._post('/admin/saveSetting', fields)
        upstream = VmqClient(base, 'integration-key')
        conn = sqlite3.connect(':memory:', check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(db.SCHEMA + payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
        db._conn = conn
        app.dependency_overrides[require_merchant] = lambda: {'id': 'manager', 'store_id': 'isolated', 'role': 'manager'}
        monkeypatch.setattr(payment_listener, '_settings', lambda _: {'base_url': base, 'secret': 'integration-key'})
        monkeypatch.setattr(payment_listener, '_trusted_channel', lambda *_: True)
        client = TestClient(app, base_url='https://testserver')
        code = client.post('/api/v1/merchant/payment-listener/pair-code').json()['data']['code']
        token = client.post('/api/v1/payment-listener/pair', json={'code': code}).json()['data']['deviceToken']
        headers = {'Authorization': 'Bearer ' + token}
        assert client.post('/api/v1/payment-listener/heartbeat', headers=headers).json()['data']['vmqReachable']
        assert upstream.state()['state'] == '1'
        callback = 'http://127.0.0.1:%d/callback' % http.server_port
        order = upstream.create('success-order', 1, 123, callback)
        assert vmq_protocol.yuan_to_cents(str(order['reallyPrice'])) == 123
        body = {'eventId': 'a'*32, 'channel': 1, 'amountCents': 123}
        assert client.post('/api/v1/payment-listener/events', headers=headers, json=body).status_code == 200
        assert len(events) == 1 and events[0]['payId'] == 'success-order'
        assert upstream.order(order['orderId'])['state'] == 1
        assert client.post('/api/v1/payment-listener/events', headers=headers, json=body).status_code == 200
        assert len(events) == 1
        second = upstream.create('callback-error', 1, 246, callback)
        second_body = {'eventId': 'b'*32, 'channel': 1, 'amountCents': 246}
        assert client.post('/api/v1/payment-listener/events', headers=headers, json=second_body).status_code == 200
        assert upstream.order(second['orderId'])['state'] == 2
        assert conn.execute("SELECT state FROM payment_listener_events WHERE event_id=?", ('b'*32,)).fetchone()[0] == 'review'
        assert client.post('/api/v1/payment-listener/events', headers=headers, json=second_body).status_code == 200
        assert len(events) == 2
    finally:
        app.dependency_overrides.clear()
        if db._conn is not old:
            db._conn.close()
        db._conn = old
        http.shutdown(); http.server_close(); thread.join(timeout=5)
        process.terminate()
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired: process.kill(); process.wait()


def test_real_vmq_checkout_callback_updates_somnia(monkeypatch):
    """Use real Vmq and Somnia checkout/notify routes; all data and funds are synthetic."""
    import hashlib
    from somnia.seed import seed

    port = unused_port(); base = 'http://127.0.0.1:%d' % port
    env = os.environ.copy()
    env.update(SERVER_ADDRESS='127.0.0.1', SERVER_PORT=str(port),
               SPRING_DATASOURCE_URL='jdbc:h2:mem:somnia_checkout_integration;DB_CLOSE_DELAY=-1',
               SPRING_JPA_SHOW_SQL='false')
    process = subprocess.Popen([os.environ.get('SOMNIA_TEST_JAVA', 'java'), '-jar', WAR], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    bridge = {'client': None, 'callbacks': []}
    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            response = bridge['client'].get(self.path)
            bridge['callbacks'].append((self.path, response.text))
            content = response.text.encode('utf-8')
            self.send_response(response.status_code); self.end_headers(); self.wfile.write(content)
        def log_message(self, *_): pass
    http = ThreadingHTTPServer(('127.0.0.1', 0), Callback)
    thread = threading.Thread(target=http.serve_forever, daemon=True); thread.start()
    callback_base = 'http://127.0.0.1:%d' % http.server_port
    secret = 'integration-only-key'; wx = 'wxp://isolated-test-code'; ali = 'alipay://isolated-test-code'
    digest = hashlib.sha256(wx.encode()).hexdigest()
    for name, value in {'STORE_ID':'s01', 'BASE_URL':base, 'CALLBACK_BASE_URL':callback_base,
                        'ACCOUNT_ID':'isolated-account', 'SECRET':secret, 'ADMIN_USER':'admin',
                        'ADMIN_PASSWORD':'admin', 'WECHAT_SHA256':digest,
                        'ALIPAY_SHA256':hashlib.sha256(ali.encode()).hexdigest()}.items():
        monkeypatch.setenv('SOMNIA_VMQ_' + name, value)
    previous = db._conn
    try:
        admin = VmqAdmin(base, 'placeholder')
        for _ in range(100):
            try: admin._post('/login', {'user': 'admin', 'pass': 'admin'}); break
            except VmqError:
                if process.poll() is not None: pytest.fail('Vmq exited during startup')
                time.sleep(.2)
        else: pytest.fail('Vmq startup timed out')
        values = admin._post('/admin/getSettings')
        values.update({'key':secret, 'wxpay':wx, 'zfbpay':ali})
        admin._post('/admin/saveSetting', {k:values[k] for k in ('user','pass','notifyUrl','returnUrl','key','wxpay','zfbpay','close','payQf')})
        conn = sqlite3.connect(':memory:', check_same_thread=False); conn.row_factory = sqlite3.Row
        conn.executescript(db.SCHEMA + payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
        db._conn = conn; seed()
        client = TestClient(app, base_url='https://testserver'); bridge['client'] = client
        manager_login = client.post('/api/v1/auth/merchant/login', json={'username':'manager','password':'manager123'})
        manager = {'Authorization':'Bearer ' + manager_login.json()['data']['accessToken']}
        db.execute("INSERT INTO vmq_settings (store_id,base_url,callback_base_url,account_id,secret,wechat_enabled,wechat_verified,wechat_digest,updated_at) VALUES (?,?,?,?,?,1,1,?,?)",
                   ('s01', base, callback_base, 'isolated-account', secret, digest, 'test'))
        db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
        authorized = client.post('/api/v1/merchant/payment-listener/authorize', headers=manager)
        assert authorized.status_code == 200, authorized.text
        device = {'Authorization':'Bearer ' + authorized.json()['data']['deviceToken']}
        heartbeat = client.post('/api/v1/payment-listener/heartbeat', headers=device)
        assert heartbeat.status_code == 200 and heartbeat.json()['data']['vmqReachable']
        session = client.post('/api/v1/sessions', json={'tableCode':'t-a1b2c3'}).json()['data']
        customer = {'Authorization':'Bearer ' + session['tableToken']}
        response = client.post('/api/v1/orders', headers=customer, json={
            'items':[{'dishId':'d3001','skuId':'d3001-mid','quantity':1, 'confirmedPrice': 500}], 'clientOrderNo':'vmq-integration-order'})
        assert response.status_code == 200, response.text
        order = response.json()['data']; assert order['paidAt'] is None
        call = client.post('/api/v1/service-calls', headers=customer, json={'kind':'bill'}).json()['data']
        result = client.post('/api/v1/merchant/service-calls/' + call['id'] + '/checkout', headers=manager, json={'channel':1})
        assert result.status_code == 200, result.text
        checkout = result.json()['data']; assert checkout['state'] == 'waiting'
        event = {'eventId':'c'*32, 'channel':1, 'amountCents':checkout['totalCents']}
        sent = client.post('/api/v1/payment-listener/events', headers=device, json=event)
        assert sent.status_code == 200, sent.text
        assert bridge['callbacks'] and bridge['callbacks'][-1][1] == 'success'
        paid = client.get('/api/v1/orders/' + order['orderId'], headers=customer).json()['data']
        assert paid['paidAt'] and paid['status'] == 'pending_accept'
        summary = client.get('/api/v1/merchant/stats/summary', headers=manager).json()['data']
        assert summary['revenue'] == checkout['totalCents']
        assert client.post('/api/v1/payment-listener/events', headers=device, json=event).status_code == 200
        assert len(bridge['callbacks']) == 1
        assert db.query_one("SELECT COUNT(*) AS n FROM checkout_audit WHERE event='confirmed_automatic'")['n'] == 1
    finally:
        app.dependency_overrides.clear()
        if db._conn is not previous: db._conn.close()
        db._conn = previous
        http.shutdown(); http.server_close(); thread.join(timeout=5)
        process.terminate()
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired: process.kill(); process.wait()

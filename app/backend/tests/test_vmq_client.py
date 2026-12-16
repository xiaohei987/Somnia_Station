import pytest
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from somnia.vmq_client import VmqAdmin, VmqClient, VmqError
from somnia.vmq_protocol import create_signature, _sign


def test_listener_protocol_and_uncertain_push_result(monkeypatch):
    monkeypatch.setattr('somnia.vmq_client.time.time', lambda: 1700000000.125)
    calls = []
    def transport(path, params):
        calls.append((path, params))
        # Vmq may have changed the order before a callback error is returned.
        return {'code': -1, 'msg': 'callback failed'} if path == '/appPush' else {'code': 1}
    client = VmqClient('https://vmq.local', 'key', transport)
    client.listener_heartbeat()
    with pytest.raises(VmqError):
        client.listener_push(2, 1010)
    assert calls == [
        ('/appHeart', {'t': '1700000000125', 'sign': _sign(('1700000000125',), 'key')}),
        ('/appPush', {'type': '2', 'price': '10.10', 't': '1700000000125',
                      'sign': _sign(('2', '10.10', '1700000000125'), 'key')}),
    ]
    for invalid in (0, 3, True):
        with pytest.raises(ValueError):
            client.listener_push(invalid, 100)
    assert len(calls) == 2


def test_create_uses_vmq_protocol_and_keeps_secret_server_side():
    requests = []
    def transport(path, params):
        requests.append((path, params))
        return {'code': 1, 'data': {'orderId': 'remote'}}
    client = VmqClient('http://vmq.local:8080', 'secret', transport)
    assert client.create('co_1', 2, 1010, 'https://somnia.local/callback')['orderId'] == 'remote'
    path, params = requests[0]
    assert path == '/createOrder' and params['price'] == '10.10'
    assert params['sign'] == create_signature('co_1', 'co_1', 2, '10.10', 'secret')
    assert 'secret' not in str(params)


def test_unconfirmed_response_raises_without_echoing_remote_body():
    client = VmqClient('https://vmq.local', 'secret', lambda *_: {'code': -1, 'msg': 'sensitive remote message'})
    with pytest.raises(VmqError) as error:
        client.create('co_1', 1, 100, 'https://somnia.local/callback')
    assert 'sensitive' not in str(error.value)


@pytest.mark.parametrize('base', ['file:///etc/passwd', 'http://user:pass@host', 'http://host/?query=1', 'javascript:alert(1)'])
def test_rejects_unsafe_base_urls(base):
    with pytest.raises(ValueError):
        VmqClient(base, 'secret')


def test_sync_codes_preserves_other_vmq_settings_and_checks_remote_result(monkeypatch):
    admin = VmqAdmin('http://vmq.local', 'key')
    values = {'user': 'admin', 'pass': 'password', 'notifyUrl': 'http://callback', 'returnUrl': '',
              'key': 'key', 'wxpay': 'old-wx', 'zfbpay': 'old-ali', 'close': '5', 'payQf': '1'}
    calls = []
    def post(path, params=None, image=None):
        calls.append(path)
        if path == '/admin/getSettings': return dict(values)
        if path == '/deQrcode2': return 'wxp://new-code'
        if path == '/admin/saveSetting': values.update(params)
    monkeypatch.setattr(admin, '_post', post)
    result = admin.sync_codes('admin', 'password', b'png', None)
    assert result == {'wechat': 'wxp://new-code', 'alipay': 'old-ali'}
    assert values['notifyUrl'] == 'http://callback' and values['key'] == 'key'
    assert calls == ['/login', '/admin/getSettings', '/deQrcode2', '/admin/saveSetting', '/admin/getSettings']


def test_sync_does_not_write_when_key_mismatches(monkeypatch):
    admin = VmqAdmin('http://vmq.local', 'wrong')
    values = {'user': 'a', 'pass': 'p', 'notifyUrl': '', 'returnUrl': '', 'key': 'right',
              'wxpay': '', 'zfbpay': '', 'close': '5', 'payQf': '1'}
    calls = []
    def post(path, params=None, image=None):
        calls.append(path)
        return values if path == '/admin/getSettings' else None
    monkeypatch.setattr(admin, '_post', post)
    with pytest.raises(VmqError):
        admin.sync_codes('a', 'p', b'png', None)
    assert calls == ['/login', '/admin/getSettings']


def test_admin_http_cookie_and_multipart_round_trip():
    values = {'user': 'admin', 'pass': 'password', 'notifyUrl': 'http://callback', 'returnUrl': '',
              'key': 'key', 'wxpay': 'old', 'zfbpay': '', 'close': '5', 'payQf': '1'}
    seen = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers['Content-Length']))
            seen.append((self.path, self.headers.get('Cookie', ''), body))
            self.send_response(200)
            if self.path == '/login': self.send_header('Set-Cookie', 'JSESSIONID=test; Path=/')
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            if self.path == '/admin/saveSetting':
                values.update({k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()})
            data = values if self.path == '/admin/getSettings' else 'wxp://new' if self.path == '/deQrcode2' else None
            self.wfile.write(json.dumps({'code': 1, 'data': data}).encode())
        def log_message(self, *_): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        admin = VmqAdmin('http://127.0.0.1:%d' % server.server_port, 'key')
        assert admin.sync_codes('admin', 'password', b'PNGDATA', None)['wechat'] == 'wxp://new'
        upload = next(item for item in seen if item[0] == '/deQrcode2')
        assert upload[1] == 'JSESSIONID=test'
        assert b'name="file"' in upload[2] and b'PNGDATA\r\n--' in upload[2] and upload[2].endswith(b'--\r\n')
        assert values['wxpay'] == 'wxp://new' and values['notifyUrl'] == 'http://callback'
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_sync_identity_mismatch_cannot_write_and_uncertain_write_is_distinguished(monkeypatch):
    import hashlib
    from somnia.vmq_client import VmqCodeMismatch, VmqSyncUncertain
    admin = VmqAdmin('http://vmq.local', 'key')
    values = {'user': 'admin', 'pass': 'pass', 'notifyUrl': '', 'returnUrl': '', 'key': 'key',
              'wxpay': 'wx-old', 'zfbpay': 'ali', 'close': '5', 'payQf': '1'}
    calls = []
    def post(path, params=None, image=None):
        calls.append(path)
        if path == '/admin/getSettings': return dict(values)
        if path == '/deQrcode2': return 'wx-new'
        if path == '/admin/saveSetting': raise VmqError('timeout')
    monkeypatch.setattr(admin, '_post', post)
    digest = lambda value: hashlib.sha256(value.encode()).hexdigest()
    with pytest.raises(VmqCodeMismatch):
        admin.sync_codes('admin', 'pass', b'image', None, (digest('other'), digest('ali')))
    assert '/admin/saveSetting' not in calls
    with pytest.raises(VmqSyncUncertain):
        admin.sync_codes('admin', 'pass', b'image', None, (digest('wx-new'), digest('ali')))


def test_single_channel_sync_preserves_disabled_channel(monkeypatch):
    import hashlib
    admin = VmqAdmin('http://vmq.local', 'key')
    values = {'user': 'admin', 'pass': 'pass', 'notifyUrl': '', 'returnUrl': '', 'key': 'key',
              'wxpay': 'wx-old', 'zfbpay': 'unconfigured', 'close': '5', 'payQf': '1'}
    def post(path, params=None, image=None):
        if path == '/admin/getSettings': return dict(values)
        if path == '/deQrcode2': return 'wx-new'
        if path == '/admin/saveSetting': values.update(params)
    monkeypatch.setattr(admin, '_post', post)
    result = admin.sync_codes('admin', 'pass', b'image', None,
                              (hashlib.sha256(b'wx-new').hexdigest(), None))
    assert result == {'wechat': 'wx-new', 'alipay': 'unconfigured'}

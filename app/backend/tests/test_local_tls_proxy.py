"""本地 TLS 终结代理的转发头：客户端 Host 必须回传为 X-Forwarded-Host。

代理按「固定上游」设计剥掉 Host，但后端 client_base_url 依赖转发头推断
桌台二维码 / 菜品图片的对外地址；Host 一旦丢失，地址会被写成
https://127.0.0.1:8000，手机上点开点餐页必然连不上。
本测试用普通 HTTP 起一对「回显上游 + 代理」验证改写规则，不涉及 TLS 证书逻辑。
"""
import http.client
import importlib.util
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

PROXY_FILE = Path(__file__).resolve().parent.parent / 'data' / 'local-tls' / 'proxy.py'
_spec = importlib.util.spec_from_file_location('local_tls_proxy', PROXY_FILE)
proxy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(proxy)


class EchoHandler(BaseHTTPRequestHandler):
    """把上游实际收到的地址相关头回显成 JSON。"""
    def do_GET(self):
        body = json.dumps({
            'host': self.headers.get('Host'),
            'forwardedHosts': self.headers.get_all('X-Forwarded-Host') or [],
            'forwardedProtos': self.headers.get_all('X-Forwarded-Proto') or [],
        }).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


class LocalTlsProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = ThreadingHTTPServer(('127.0.0.1', 0), EchoHandler)
        cls.gateway = ThreadingHTTPServer(('127.0.0.1', 0), proxy.ProxyHandler)
        cls.upstream.daemon_threads = cls.gateway.daemon_threads = True
        for server in (cls.upstream, cls.gateway):
            threading.Thread(target=server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        for server in (cls.gateway, cls.upstream):
            server.shutdown()
            server.server_close()

    def test_client_host_forwarded_and_forged_headers_dropped(self):
        with patch.object(proxy, 'UPSTREAM_HOST', '127.0.0.1'), \
             patch.object(proxy, 'UPSTREAM_PORT', self.upstream.server_address[1]):
            conn = http.client.HTTPConnection('127.0.0.1', self.gateway.server_address[1], timeout=5)
            try:
                conn.request('GET', '/api/v1/health', headers={
                    'Host': '192.168.1.10:18443',
                    'X-Forwarded-Host': 'evil.example',
                    'X-Forwarded-Proto': 'http',
                })
                payload = json.loads(conn.getresponse().read())
            finally:
                conn.close()
        self.assertEqual(payload['forwardedHosts'], ['192.168.1.10:18443'])
        self.assertEqual(payload['forwardedProtos'], ['https'])
        self.assertEqual(payload['host'], '127.0.0.1:%d' % self.upstream.server_address[1])

    def test_client_base_url_uses_forwarded_host(self):
        from fastapi import FastAPI, Request
        from fastapi.testclient import TestClient
        from somnia import config
        from somnia.deps import client_base_url
        app = FastAPI()

        @app.get('/probe')
        def probe(request: Request):
            return {'base': client_base_url(request)}

        client = TestClient(app)
        with patch.object(config, 'PUBLIC_BASE_URL', ''):
            direct = client.get('/probe').json()['base']
            via_proxy = client.get('/probe', headers={
                'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': '192.168.1.10:18443',
            }).json()['base']
        self.assertEqual(direct, 'http://testserver')
        self.assertEqual(via_proxy, 'https://192.168.1.10:18443')


if __name__ == '__main__':
    unittest.main()

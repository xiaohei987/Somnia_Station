"""Upgrade a real service worker from an old cached shell to the current shell."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def service_worker_versions():
    """Parse the shipped service worker so the simulated old shell follows version bumps."""
    text = (ROOT / 'static' / 'sw.js').read_text(encoding='utf-8')
    cache = re.search(r"somnia-v(\d+)", text).group(1)
    asset = re.search(r"app\.js\?v=(\d+)", text).group(1)
    return {
        'cache': 'somnia-v' + cache,
        'old_cache': 'somnia-v%d' % (int(cache) - 1),
        'asset': 'app.js?v=' + asset,
        'old_asset': 'app.js?v=%d' % (int(asset) - 1),
    }


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def start_proxy(backend_port, proxy_port, old):
    class Proxy(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def forward(self):
            body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
            if old.get('fail') and self.path == '/static/icons/icon-192.png':
                self.send_response(503)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            headers = {key: value for key, value in self.headers.items() if key.lower() not in ('host', 'connection', 'content-length', 'accept-encoding')}
            conn = http.client.HTTPConnection('127.0.0.1', backend_port, timeout=10)
            conn.request(self.command, self.path, body=body, headers=headers)
            response = conn.getresponse()
            content = response.read()
            if old['enabled'] and (self.path == '/sw.js' or self.path == '/m/'):
                versions = old['versions']
                content = content.replace(versions['cache'].encode(), versions['old_cache'].encode()).replace(versions['asset'].encode(), versions['old_asset'].encode())
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in ('content-length', 'transfer-encoding', 'connection', 'content-encoding'):
                    self.send_header(key, value)
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            conn.close()

        do_GET = forward
        do_POST = forward
        do_PUT = forward

    proxy = ThreadingHTTPServer(('127.0.0.1', proxy_port), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    return proxy


def wait_for_cache(page, name, absent=None, timeout=30):
    """Poll real cache keys; wait_for_function does not await Promise results."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        keys = page.evaluate('caches.keys()')
        if name in keys and (absent is None or absent not in keys):
            return
        time.sleep(.2)
    raise AssertionError('cache %r not active; keys=%s' % (name, page.evaluate('caches.keys()')))


def main():
    versions = service_worker_versions()
    with tempfile.TemporaryDirectory() as directory:
        backend_port, proxy_port = free_port(), free_port()
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = directory
        backend = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(backend_port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        old = {'enabled': True, 'versions': versions}

        proxy = start_proxy(backend_port, proxy_port, old)
        base = f'http://127.0.0.1:{proxy_port}'
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(f'http://127.0.0.1:{backend_port}/api/v1/health', timeout=.2).close()
                    break
                except Exception:
                    if backend.poll() is not None:
                        raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else:
                raise RuntimeError('backend did not start')
            with sync_playwright() as p:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                for username, password in (('test', 'test123?'), ('manager', 'manager123')):
                    old['enabled'] = True
                    context = browser.new_context(viewport={'width': 375, 'height': 812})
                    page = context.new_page()
                    page.goto(base + '/m/')
                    page.locator('#username').fill(username)
                    page.locator('#password').fill(password)
                    page.locator('#doLogin').click()
                    page.locator('#logoutBtn').wait_for()
                    assert page.locator('[data-view=test]').count() == (1 if username == 'test' else 0)
                    page.wait_for_function("!!navigator.serviceWorker.controller")
                    wait_for_cache(page, versions['old_cache'])
                    old_session = page.evaluate("localStorage.getItem('somnia:merchant:session')")
                    assert versions['old_asset'] in page.locator('script[src*="merchant/app.js"]').get_attribute('src')
                    old['enabled'] = False
                    old['fail'] = True
                    page.evaluate("navigator.serviceWorker.getRegistration().then(r => r.update()).catch(() => {})")
                    page.locator('#pwaUpdateStatus').wait_for()
                    assert versions['old_cache'] in page.evaluate('caches.keys()')
                    assert page.locator('#logoutBtn').count() == 1
                    old['fail'] = False
                    page.evaluate("navigator.serviceWorker.getRegistration().then(r => r.update())")
                    wait_for_cache(page, versions['cache'], absent=versions['old_cache'])
                    page.reload()
                    page.locator('#logoutBtn').wait_for()
                    assert page.locator('[data-view=test]').count() == (1 if username == 'test' else 0)
                    assert versions['asset'] in page.locator('script[src*="merchant/app.js"]').get_attribute('src')
                    assert page.evaluate("localStorage.getItem('somnia:merchant:session')") == old_session
                    context.close()
                browser.close()
            print('PASS: test and manager sessions survive service-worker cache upgrade')
        finally:
            proxy.shutdown()
            proxy.server_close()
            backend.terminate()
            backend.wait(timeout=10)


if __name__ == '__main__':
    main()

"""Browser checks for merchant order pagination and safe order actions.

Uses a disposable local backend and mocked API responses; no production data is touched.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as data_dir:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = 'http://127.0.0.1:' + str(port)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close()
                    break
                except Exception:
                    if server.poll() is not None:
                        raise RuntimeError('Backend stopped before test')
                    time.sleep(.1)
            else:
                raise RuntimeError('Backend did not start')
            with sync_playwright() as p:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                context = browser.new_context(service_workers='block')
                context.add_init_script("localStorage.setItem('somnia:merchant:token','test')")
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                calls = []
                orders = [dict(orderId='o' + str(i), no='NO' + str(i), status='pending_accept',
                               table={'name': '桌' + str(i)}, createdAt='2026-11-04T08:00:00Z', diners=2,
                               note='整单备注', amount={'total': 1200, 'itemCount': 1},
                               items=[{'name': '测试菜', 'quantity': 1, 'price': 1200, 'subtotal': 1200, 'note': '少辣'}])
                          for i in range(25)]
                def api(route):
                    req = route.request
                    parsed = urlparse(req.url)
                    path = parsed.path.removeprefix('/api/v1')
                    query = parse_qs(parsed.query)
                    if path == '/auth/merchant/me': data = {'user': {'role': 'manager', 'displayName': '店长'}}
                    elif path == '/merchant/store': data = {'name': '测试门店'}
                    elif path == '/merchant/tables': data = {'list': []}
                    elif path == '/merchant/service-calls': data = {'list': [], 'total': 0}
                    elif path == '/merchant/orders/summary': data = {'pending_accept': 25, 'pendingTotal': 25}
                    elif path == '/merchant/orders/pending-snapshot': data = {'orderIds': [order['orderId'] for order in orders if order['status'] == 'pending_accept']}
                    elif path == '/merchant/orders/events': data = {'cursor': 1, 'events': [], 'firstPoll': True}
                    elif path == '/merchant/orders':
                        status = query.get('status', [''])[0]
                        rows = orders if status in ('pending_all', 'pending_accept') else []
                        size = int(query.get('pageSize', [20])[0]); num = int(query.get('page', [1])[0])
                        data = {'list': rows[(num - 1) * size:num * size], 'total': len(rows), 'page': num, 'pageSize': size}
                    elif path.endswith('/accept'):
                        calls.append(path)
                        time.sleep(.4)
                        if len(calls) == 2:
                            route.abort(); return
                        route.fulfill(status=409, content_type='application/json', body=json.dumps({'code': 1006, 'message': '状态已变化'})); return
                    elif path.startswith('/merchant/orders/'):
                        data = next(item for item in orders if item['orderId'] == path.split('/')[-1])
                    else: raise AssertionError('Unexpected API: ' + req.url)
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'data': data}))
                context.route('**/api/v1/**', api)
                page.goto(base + '/m/')
                page.locator('#moreOrders').wait_for()
                assert page.locator('[data-order-details]').count() == 20
                page.locator('#moreOrders').click()
                page.wait_for_function("document.querySelectorAll('[data-order-details]').length === 25")
                page.locator('[data-order-details]').first.click()
                page.get_by_text('NO0', exact=False).wait_for()
                assert '少辣' in page.locator('.sheet').inner_text()
                page.locator('.sheet [data-close]').click()
                page.on('dialog', lambda dialog: dialog.accept())
                page.locator('[data-act=accept]').first.evaluate('(button) => { button.click(); button.click(); }')
                page.get_by_text('订单状态已变化，正在刷新').wait_for()
                assert len(calls) == 1
                page.locator('[data-act=accept]').nth(1).click()
                page.get_by_text('操作结果待确认，订单当前状态：待接单').wait_for()
                assert len(calls) == 2
                page.locator('[data-tab=cooking]').click()
                page.get_by_text('暂无订单').wait_for()
                assert page.locator('[data-order-details]').count() == 0
                assert not errors, errors
                browser.close()
                print('PASS: pagination, details, conflict refresh and state filters')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill(); server.wait()


if __name__ == '__main__':
    main()

"""Browser acceptance for per-device do-not-disturb and live order reminders."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def test_mute_preserves_order_reminders():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = directory
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close()
                    break
                except Exception:
                    if server.poll() is not None:
                        raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else:
                raise RuntimeError('backend did not start')
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(viewport={'width': 320, 'height': 700}, service_workers='block')
                context.add_init_script('''
                  window.__sounds = 0; window.__vibrations = 0;
                  window.AudioContext = function () { window.__sounds++; return {
                    currentTime: 0, destination: {},
                    createOscillator: () => ({frequency: {}, connect() {}, start() {}, stop() {}}),
                    createGain: () => ({gain: {setValueAtTime() {}, exponentialRampToValueAtTime() {}}, connect() {}})
                  }; };
                  Object.defineProperty(navigator, 'vibrate', {value: () => { window.__vibrations++; return true; }});
                ''')
                page = context.new_page()
                page.goto(base + '/m/')
                page.locator('#username').fill('test')
                page.locator('#password').fill('test123?')
                page.locator('#doLogin').click()
                page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=settings]').click()
                toggle = page.locator('#muteAlerts')
                assert toggle.get_attribute('aria-pressed') == 'false'
                assert toggle.bounding_box()['height'] >= 44
                toggle.click()
                assert toggle.get_attribute('aria-pressed') == 'true'
                page.reload()
                page.locator('[data-view=settings]').click()
                assert toggle.get_attribute('aria-pressed') == 'true'
                # Allow the initial cursor and pending snapshot to settle before creating a new order.
                page.wait_for_timeout(5500)
                token = page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                headers = {'Authorization': 'Bearer ' + token}
                url = base + '/api/v1/merchant/test-tools/operations'
                response = context.request.post(url, headers=headers, data={'requestId': 'mute_orders_123', 'action': 'orders'})
                assert response.ok, response.text()
                page.get_by_text('有 1 个新订单，请及时接单').wait_for(timeout=12000)
                assert page.locator('#pendingPill').inner_text() == '待接单 1'
                assert page.evaluate('window.__sounds === 0 && window.__vibrations === 0')
                page.locator('#muteAlerts').click()
                assert toggle.get_attribute('aria-pressed') == 'false'
                response = context.request.post(url, headers=headers, data={'requestId': 'unmute_orders_123', 'action': 'orders'})
                assert response.ok, response.text()
                page.get_by_text('有 1 个新订单，请及时接单').wait_for(timeout=12000)
                page.wait_for_function("document.querySelector('#pendingPill').textContent === '待接单 2' && window.__sounds === 1 && window.__vibrations === 1", timeout=12000)
                # The same regular settings control is available to the merchant account.
                other = browser.new_context(viewport={'width': 320, 'height': 700}, service_workers='block')
                merchant = other.new_page(); merchant.goto(base + '/m/')
                merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                merchant.locator('[data-view=settings]').click()
                assert merchant.locator('#muteAlerts').get_attribute('aria-pressed') == 'false'
                merchant.locator('#muteAlerts').click()
                assert merchant.locator('#muteAlerts').get_attribute('aria-pressed') == 'true'
                browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill(); server.wait()


def test_event_reconciliation_boundaries():
    """Control snapshots and event batches to exercise races without waiting on timers."""
    import json
    from urllib.parse import parse_qs, urlparse

    def order(number, status='pending_accept'):
        return {'orderId': str(number), 'no': str(number), 'status': status,
                'table': {'name': '测试桌'}, 'createdAt': '2026-11-06T08:00:00Z',
                'diners': 1, 'items': [], 'amount': {'total': 100, 'itemCount': 1}}

    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = directory
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close(); break
                except Exception:
                    if server.poll() is not None: raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else: raise RuntimeError('backend did not start')
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(service_workers='block')
                context.add_init_script('''
                  localStorage.setItem('somnia:merchant:token', 'test');
                  window.__vibrations = 0;
                  Object.defineProperty(navigator, 'vibrate', {value: () => { window.__vibrations++; return true; }});
                  window.AudioContext = function () { return {currentTime: 0, destination: {},
                    createOscillator: () => ({frequency: {}, connect() {}, start() {}, stop() {}}),
                    createGain: () => ({gain: {setValueAtTime() {}, exponentialRampToValueAtTime() {}}, connect() {}})}; };
                  window.setInterval = fn => { window.__pollTick = fn; return 1; };
                  window.clearInterval = () => {};
                  window.__hidden = false;
                  Object.defineProperty(document, 'hidden', {get: () => window.__hidden});
                ''')
                state = {'orders': [order(i) for i in range(101)], 'cursor': 0,
                         'events': [], 'since': [], 'snapshots': 0, 'fail_snapshot': False, 'swap_after_snapshot': False}
                def api(route):
                    req = route.request; parsed = urlparse(req.url)
                    path = parsed.path.removeprefix('/api/v1'); q = parse_qs(parsed.query)
                    if path == '/auth/merchant/me': data = {'user': {'role': 'manager', 'displayName': '店长'}}
                    elif path == '/merchant/store': data = {'name': '测试门店'}
                    elif path == '/merchant/tables': data = {'list': []}
                    elif path == '/merchant/service-calls': data = {'list': [], 'total': 0}
                    elif path == '/merchant/orders/summary':
                        pending = sum(o['status'] == 'pending_accept' for o in state['orders'])
                        pay = sum(o['status'] == 'pending_pay' for o in state['orders'])
                        data = {'pending_accept': pending, 'pendingTotal': pending + pay}
                    elif path == '/merchant/orders/pending-snapshot':
                        state['snapshots'] += 1
                        if state['fail_snapshot']:
                            state['fail_snapshot'] = False
                            route.fulfill(status=503, content_type='application/json', body=json.dumps({'code': 5000, 'message': '临时故障'})); return
                        data = {'orderIds': [o['orderId'] for o in state['orders'] if o['status'] == 'pending_accept']}
                        if state['swap_after_snapshot']:
                            state['swap_after_snapshot'] = False
                            state['orders'][0]['status'] = 'cooking'
                            state['orders'].append(order('replacement'))
                    elif path == '/merchant/orders/events':
                        since = int(q.get('since', ['0'])[0]); state['since'].append(since)
                        # since=0 deliberately establishes the current cursor and skips history.
                        if not since: data = {'events': [], 'cursor': state['cursor'], 'firstPoll': True}
                        else:
                            events = [e for e in state['events'] if e['id'] > since][:100]
                            data = {'events': events, 'cursor': events[-1]['id'] if events else since}
                    elif path == '/merchant/orders':
                        status = q.get('status', [''])[0]; size = int(q.get('pageSize', ['20'])[0]); num = int(q.get('page', ['1'])[0])
                        rows = [o for o in state['orders'] if o['status'] == status or (status == 'pending_all' and o['status'] in ('pending_pay', 'pending_accept'))]
                        data = {'list': rows[(num-1)*size:num*size], 'total': len(rows), 'page': num, 'pageSize': size}
                    else: raise AssertionError('Unexpected API: ' + req.url)
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'data': data}))
                context.route('**/api/v1/**', api)
                page = context.new_page(); page.goto(base + '/m/')
                page.locator('#logoutBtn').wait_for()
                page.wait_for_timeout(300)
                assert state['snapshots'] >= 1 and page.locator('#pendingPill').inner_text() == '待接单 101'
                assert page.evaluate('window.__vibrations') == 0
                # With a zero cursor, pending-pay and an already-cancelled order must not notify.
                state['orders'] += [order('pay', 'pending_pay'), order('cancel', 'cancelled')]
                state['cursor'] = 2; state['events'] = [{'id': 1}, {'id': 2}]
                page.evaluate('async () => { await window.__pollTick(); }'); page.wait_for_timeout(300)
                assert state['since'][-1] == 0 and page.evaluate('window.__vibrations') == 0
                assert page.locator('#pendingPill').inner_text() == '待接单 101'
                # Same pending-pay order becomes payable after the first-poll race; snapshot catches it.
                state['orders'][-2]['status'] = 'pending_accept'; state['cursor'] = 3; state['events'].append({'id': 3})
                page.evaluate('async () => { await window.__pollTick(); }')
                page.wait_for_function("document.querySelector('#pendingPill').textContent === '待接单 102' && window.__vibrations === 1")
                page.wait_for_load_state('networkidle')
                # Repeated event pages do not repeat the notification.
                page.evaluate('async () => { await window.__pollTick(); }'); page.wait_for_timeout(300)
                assert page.evaluate('window.__vibrations') == 1
                # A failed snapshot must be retried without advancing the cursor.
                state['orders'].append(order('new')); state['cursor'] = 4; state['events'].append({'id': 4}); state['fail_snapshot'] = True
                page.evaluate('async () => { await window.__pollTick(); }'); page.wait_for_timeout(300)
                assert page.evaluate('window.__vibrations') == 1
                page.evaluate('async () => { await window.__pollTick(); }')
                page.wait_for_function('window.__vibrations === 2')
                page.wait_for_load_state('networkidle')
                assert state['since'][-2:] == [3, 3]
                # Batch drain crosses 100 events while emitting only one alert for a new pending order.
                state['orders'].append(order('batch'))
                state['events'] += [{'id': n} for n in range(5, 126)]; state['cursor'] = 125
                page.evaluate('async () => { await window.__pollTick(); }')
                page.wait_for_function('window.__vibrations === 3')
                page.wait_for_load_state('networkidle')
                page.wait_for_timeout(300)
                assert state['since'][-2:] == [4, 104] and page.evaluate('window.__vibrations') == 3
                # A same-count replacement after a complete snapshot produces exactly
                # one new notification at the next reconciliation, not an old-order alert.
                state['swap_after_snapshot'] = True
                page.evaluate('async () => { await window.__pollTick(); }'); page.wait_for_timeout(300)
                page.evaluate('async () => { await window.__pollTick(); }'); page.wait_for_timeout(300)
                assert page.evaluate('window.__vibrations') == 4
                page.evaluate('async () => { await window.__pollTick(); }'); page.wait_for_timeout(300)
                assert page.evaluate('window.__vibrations') == 4
                # A foreground recovery reconciles orders created while hidden;
                # online events while still hidden must not trigger foreground alerts.
                page.evaluate("window.__hidden = true; document.dispatchEvent(new Event('visibilitychange'))")
                state['orders'].append(order('while-hidden'))
                state['cursor'] = 126; state['events'].append({'id': 126})
                page.evaluate("window.dispatchEvent(new Event('online'))"); page.wait_for_timeout(300)
                assert page.evaluate('window.__vibrations') == 4
                page.evaluate("window.__hidden = false; document.dispatchEvent(new Event('visibilitychange'))")
                page.wait_for_function('window.__vibrations === 5')
                page.wait_for_load_state('networkidle')
                page.evaluate("window.dispatchEvent(new Event('online'))"); page.wait_for_timeout(300)
                assert page.evaluate('window.__vibrations') == 5
                browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

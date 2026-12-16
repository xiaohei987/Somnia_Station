"""Real two-session browser acceptance of order rejection and completion."""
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


def test_order_actions_across_merchant_sessions():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = directory
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try: urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close(); break
                except Exception:
                    if server.poll() is not None: raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else: raise RuntimeError('backend startup timed out')
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                contexts = [browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block') for _ in range(2)]
                table = contexts[0].request.post(base + '/api/v1/sessions', data={'tableCode':'t-a1b2c3'}).json()['data']
                customer = {'Authorization':'Bearer ' + table['tableToken']}
                def create(key):
                    r = contexts[0].request.post(base + '/api/v1/orders', headers=customer, data={
                        'items':[{'dishId':'d3001','skuId':'d3001-mid','quantity':1, 'confirmedPrice': 500}], 'clientOrderNo':key})
                    assert r.ok, r.text()
                    return r.json()['data']
                completed = create('complete-acceptance')
                pages = [ctx.new_page() for ctx in contexts]
                for page in pages:
                    page.goto(base + '/m/'); page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                    page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                first, second = pages
                rejected = create('reject-acceptance-no-reason')
                reject_button = first.locator('[data-act=reject][data-id="' + rejected['orderId'] + '"]')
                reject_button.click()
                first.locator('.sheet.show [data-reason="其他"]').click()
                first.locator('.sheet.show #confirmReject').click()
                first.get_by_text('已拒单').wait_for()
                current = contexts[0].request.get(base + '/api/v1/orders/' + rejected['orderId'], headers=customer).json()['data']
                assert current['status'] == 'cancelled' and current['rejectReason'] == ''
                rejected = create('reject-acceptance-with-reason')
                first.locator('#refreshOrders').click()
                first.locator('[data-act=reject][data-id="' + rejected['orderId'] + '"]').click()
                first.locator('.sheet.show [data-reason="其他"]').click()
                first.locator('.sheet.show #rejectOther').fill('验收缺货')
                first.locator('.sheet.show #confirmReject').click()
                first.get_by_text('已拒单').wait_for()
                current = contexts[0].request.get(base + '/api/v1/orders/' + rejected['orderId'], headers=customer).json()['data']
                assert current['status'] == 'cancelled' and current['rejectReason'] == '验收缺货'
                second.locator('#refreshOrders').click()
                second.locator('[data-tab=cancelled]').click()
                details = second.locator('[data-order-details="' + rejected['orderId'] + '"]'); details.wait_for(); details.click()
                second.get_by_text('验收缺货', exact=False).first.wait_for()
                second.locator('.sheet.show [data-close]').click()
                first.once('dialog', lambda dialog: dialog.accept())
                first.locator('[data-act=accept][data-id="' + completed['orderId'] + '"]').click()
                first.get_by_text('已接单').wait_for()
                second.locator('[data-tab=cooking]').click()
                action = second.locator('[data-act=complete][data-id="' + completed['orderId'] + '"]'); action.wait_for()
                second.once('dialog', lambda dialog: dialog.dismiss()); action.click()
                assert contexts[0].request.get(base + '/api/v1/orders/' + completed['orderId'], headers=customer).json()['data']['status'] == 'cooking'
                second.once('dialog', lambda dialog: dialog.accept()); action.click()
                second.get_by_text('订单已完成').wait_for()
                assert contexts[0].request.get(base + '/api/v1/orders/' + completed['orderId'], headers=customer).json()['data']['status'] == 'completed'
                first.locator('[data-tab=completed]').click()
                first.locator('[data-order-details="' + completed['orderId'] + '"]').wait_for()
                browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

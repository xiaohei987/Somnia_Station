"""Real backend and browser check of dine-in/takeaway order presentation."""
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


def test_takeaway_and_dine_in_order_views():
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
                context = browser.new_context(viewport={'width': 375, 'height': 800}, service_workers='block')
                session = context.request.post(base + '/api/v1/sessions', data={'tableCode': 't-a1b2c3'}).json()['data']
                headers = {'Authorization': 'Bearer ' + session['tableToken']}
                def create(mode, note):
                    response = context.request.post(base + '/api/v1/orders', headers=headers, data={
                        'items': [{'dishId': 'd3001', 'skuId': 'd3001-mid', 'quantity': 2, 'confirmedPrice': 500, 'note': note}],
                        'diningType': mode, 'diners': 3, 'note': '整单备注', 'clientOrderNo': 'mode-' + mode,
                    })
                    assert response.ok, response.text()
                    return response.json()['data']
                takeaway = create('takeaway', '自取备注')
                dine_in = create('dine_in', '堂食备注')
                page = context.new_page(); page.goto(base + '/m/')
                page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                for item, mode in [(takeaway, 'takeaway'), (dine_in, 'dine_in')]:
                    details = page.locator('[data-order-details="' + item['orderId'] + '"]')
                    details.wait_for()
                    card = details.locator('xpath=ancestor::div[contains(concat(" ", normalize-space(@class), " "), " order-card ")]')
                    text = card.inner_text()
                    if mode == 'takeaway':
                        assert '打包自取' in text and item['pickupNo'] in text and '3号桌' not in text
                    else:
                        assert '3号桌' in text and '打包自取' not in text
                    details.click()
                    dialog = page.get_by_role('dialog')
                    dialog.get_by_text('整单备注：整单备注').wait_for()
                    body = dialog.inner_text()
                    assert '香菜牛肉（微辣） × 2' in body and '¥10.00' in body
                    if mode == 'takeaway':
                        assert item['pickupNo'] in body and '自取备注' in body and '桌台：' not in body and '人数：' not in body
                    else:
                        assert '桌台：3号桌' in body and '人数：3' in body and '堂食备注' in body
                    assert dialog.get_attribute('aria-labelledby')
                    label_id = dialog.get_attribute('aria-labelledby')
                    assert dialog.locator('[id="' + label_id + '"]').inner_text() == '订单详情'
                    assert page.evaluate("document.querySelector('[role=dialog]').contains(document.activeElement)")
                    dialog.locator('[data-close]').click(); dialog.wait_for(state='detached')
                context.route('**/merchant/orders/' + takeaway['orderId'],
                              lambda route: route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"详情加载失败"}'))
                page.locator('[data-order-details="' + takeaway['orderId'] + '"]').click()
                dialog = page.get_by_role('dialog', name='订单详情')
                dialog.get_by_role('alert').wait_for()
                assert '详情加载失败' in dialog.inner_text()
                assert page.evaluate("document.querySelector('[role=dialog]').contains(document.activeElement)")
                dialog.locator('[data-close]').click(); dialog.wait_for(state='detached')
                browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

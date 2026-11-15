"""Non-device Flutter Web to merchant H5 takeaway end-to-end acceptance."""
import importlib.util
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
spec = importlib.util.spec_from_file_location('ui_smoke_helpers', ROOT / 'tests' / 'ui_test.py')
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


def test_takeaway_flutter_to_merchant():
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
                context = browser.new_context(viewport={'width':390,'height':844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale='zh-CN', service_workers='block')
                customer = context.new_page(); customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                customer.get_by_role('button', name='打包自取 · 到取餐口取餐').click()
                ui.wait_semantics(customer, '加购香菜牛肉')
                ui.click_semantics(customer, '牛肉卷香菜，招牌')
                ui.wait_semantics(customer, '选择规格加入购物车')
                customer.get_by_role('button', name='选择规格加入购物车').click()
                ui.wait_semantics(customer, '请先选择辣度')
                customer.get_by_role('checkbox', name='微辣').click()
                customer.get_by_role('button', name='加入购物车').click()
                ui.wait_semantics(customer, '已加入购物车')
                customer.get_by_role('button', name='去结算').click()
                ui.wait_semantics(customer, '提交订单')
                ui.assert_semantics(customer, '打包自取', '香菜牛肉（微辣）')
                with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as submitted:
                    customer.get_by_role('button', name='提交订单').click()
                assert submitted.value.ok
                order = submitted.value.json()['data']
                assert order['diningType'] == 'takeaway' and order['pickupNo'] and 'table' not in order
                ui.wait_semantics(customer, '取餐号', timeout_ms=25000)
                ui.assert_semantics(customer, order['pickupNo'])
                merchant = context.new_page(); merchant.goto(base + '/m/')
                merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                details = merchant.locator('[data-order-details="' + order['orderId'] + '"]'); details.wait_for()
                card = details.locator('xpath=ancestor::div[contains(concat(" ", normalize-space(@class), " "), " order-card ")]')
                assert order['pickupNo'] in card.inner_text() and '3号桌' not in card.inner_text()
                details.click(); dialog = merchant.get_by_role('dialog', name='订单详情')
                dialog.get_by_text(order['pickupNo'], exact=False).wait_for()
                assert '微辣' in dialog.inner_text() and '桌台：' not in dialog.inner_text()
                browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


def test_open_flutter_page_refreshes_merchant_changes():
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
                context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                guide = context.new_page(); guide.goto(base + '/', wait_until='domcontentloaded')
                ui.wait_semantics(guide, '请扫描', timeout_ms=60000)
                assert not any('3号桌' in label for label in ui.semantics_labels(guide))
                guide.close()
                customer = context.new_page(); customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                ui.wait_semantics(customer, '香菜牛肉')
                login = context.request.post(base + '/api/v1/auth/merchant/login', data={'username':'manager','password':'manager123'}).json()['data']
                headers = {'Authorization':'Bearer ' + login['accessToken']}
                tables = context.request.get(base + '/api/v1/merchant/tables', headers=headers).json()['data']['list']
                table = next(t for t in tables if t['tableCode'] == 't-a1b2c3')
                changed = context.request.put(base + '/api/v1/merchant/dishes/d3001', headers=headers, data={'name':'联调新菜名'})
                assert changed.ok, changed.text()
                start = time.monotonic()
                ui.wait_semantics(customer, '联调新菜名', timeout_ms=10000)
                assert time.monotonic() - start < 10
                renamed = context.request.put(base + '/api/v1/merchant/tables/' + table['id'], headers=headers, data={'name':'联调新桌名'})
                assert renamed.ok, renamed.text()
                start = time.monotonic()
                ui.wait_semantics(customer, '联调新桌名', timeout_ms=10000)
                assert time.monotonic() - start < 10
                ui.click_semantics(customer, '牛肉卷香菜，招牌')
                ui.wait_semantics(customer, '选择规格加入购物车')
                customer.get_by_role('button', name='选择规格加入购物车').click()
                ui.wait_semantics(customer, '请先选择辣度')
                customer.get_by_role('checkbox', name='微辣').click()
                customer.get_by_role('button', name='加入购物车').click()
                ui.wait_semantics(customer, '已加入购物车')
                menu = context.request.get(base + '/api/v1/menu').json()['data']['categories']
                current = next(d for category in menu for d in category['dishes'] if d['id'] == 'd3001')
                replacement_skus = [{'skuId': 'new-' + sku['skuId'], 'optionIds': sku['optionIds']} for sku in current['skus']]
                changed = context.request.put(base + '/api/v1/merchant/dishes/d3001', headers=headers,
                                              data={'price':600, 'specs':current['specs'], 'skus':replacement_skus})
                assert changed.ok, changed.text()
                customer.get_by_role('button', name='打开购物车').click()
                ui.wait_semantics(customer, '新价', timeout_ms=10000)
                ui.assert_semantics(customer, '原价', '新价')
                customer.get_by_role('button', name='确认新价格').click()
                ui.wait_semantics(customer, '¥6')
                customer.get_by_role('button', name='返回修改').click()
                customer.get_by_role('button', name='打开购物车').click()
                ui.assert_semantics(customer, '联调新菜名', '¥6')
                customer.get_by_role('button', name='返回修改').click()
                customer.get_by_role('button', name='去结算').click()
                ui.wait_semantics(customer, '提交订单')
                with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as submitted:
                    customer.get_by_role('button', name='提交订单').click()
                assert submitted.value.ok, submitted.value.text()
                assert submitted.value.json()['data']['amount']['total'] == 600
                browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

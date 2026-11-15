"""Rotation, cached session and disabled table on real Flutter and H5 pages."""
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


def test_rotated_qr_existing_session_and_disabled_table():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = directory
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                if server.poll() is not None: raise RuntimeError('backend stopped')
                try: urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close(); break
                except Exception: time.sleep(.1)
            else: raise RuntimeError('backend startup timed out')
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    merchant_context = browser.new_context(service_workers='block')
                    merchant = merchant_context.new_page(); merchant.on('dialog', lambda dialog: dialog.accept())
                    merchant.goto(base + '/m/')
                    merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                    merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                    token = merchant.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                    auth = {'Authorization':'Bearer '+token}
                    table = next(t for t in merchant_context.request.get(base + '/api/v1/merchant/tables', headers=auth).json()['data']['list'] if t['tableCode'] == 't-a1b2c3')
                    merchant.locator('[data-view=tables]').click()
                    card = merchant.locator('.table-card').filter(has_text='3号桌')
                    card.wait_for()
                    customer_context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                    customer = customer_context.new_page()
                    customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                    customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(customer, '加购香菜牛肉')
                    ui.click_semantics(customer, '牛肉卷香菜，招牌')
                    ui.wait_semantics(customer, '选择规格加入购物车')
                    customer.get_by_role('button', name='选择规格加入购物车').click()
                    ui.wait_semantics(customer, '请先选择辣度')
                    customer.get_by_role('checkbox', name='微辣').click()
                    customer.get_by_role('button', name='加入购物车').click()
                    ui.wait_semantics(customer, '已加入购物车')
                    card.locator('[data-qr]').click(); merchant.locator('#regenerateQr').wait_for()
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/qrcode/regenerate')) as rotated:
                        merchant.locator('#regenerateQr').click()
                    assert rotated.value.ok, rotated.value.text()
                    new_code = rotated.value.json()['data']['tableCode']
                    assert new_code != 't-a1b2c3'
                    assert merchant_context.request.post(base + '/api/v1/sessions', data={'tableCode':'t-a1b2c3'}).json()['code'] == 4041
                    assert merchant_context.request.post(base + '/api/v1/sessions', data={'tableCode':new_code}).json()['code'] == 0
                    fresh_context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                    fresh = fresh_context.new_page()
                    fresh.goto(base + '/t/' + new_code, wait_until='domcontentloaded')
                    ui.wait_semantics(fresh, '请选择用餐方式', timeout_ms=60000)
                    fresh.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(fresh, 'XX 烧烤 · 3号桌')
                    fresh_context.close()
                    invalid_context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                    invalid = invalid_context.new_page()
                    invalid.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(invalid, '请选择用餐方式', timeout_ms=60000)
                    invalid.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(invalid, '桌台码无效', timeout_ms=10000)
                    assert '/t/t-a1b2c3' in invalid.url
                    invalid_context.close()
                    customer.reload(wait_until='domcontentloaded')
                    ui.wait_semantics(customer, '增加香菜牛肉数量', timeout_ms=60000)
                    ui.assert_semantics(customer, '3号桌', '¥5')
                    customer.get_by_role('button', name='打开购物车').click()
                    ui.wait_semantics(customer, '香菜牛肉（微辣）')
                    customer.get_by_role('button', name='返回修改').click()
                    merchant.locator('.sheet.show [data-sheet-close]').click()
                    card.locator('[data-edit-table]').click(); merchant.locator('#tableEnabled').uncheck()
                    with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/tables/' + table['id'])) as disabled:
                        merchant.locator('#saveTable').click()
                    assert disabled.value.ok, disabled.value.text()
                    customer.get_by_role('tab', name='餐桌号').click()
                    ui.wait_semantics(customer, '该桌台已停用', timeout_ms=10000)
                    customer.get_by_role('tab', name='主页').click()
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '该桌台已停用')
                    assert customer.get_by_role('button', name='提交订单').is_disabled()
                    customer_context.close(); merchant_context.close()
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

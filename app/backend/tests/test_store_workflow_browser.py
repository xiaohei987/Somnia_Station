"""Opened Flutter page tracks store availability and merchant rejection."""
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


def test_store_status_and_rejection_update_open_customer_page():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = directory
        server = subprocess.Popen([sys.executable,'run.py','--host','127.0.0.1','--port',str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                    customer_context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                    customer = customer_context.new_page()
                    customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                    customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(customer, '加购香菜牛肉')
                    customer.get_by_role('button', name='加购香菜牛肉').click()
                    ui.wait_semantics(customer, '请先选择辣度')
                    customer.get_by_role('checkbox', name='微辣').click()
                    customer.get_by_role('button', name='加入购物车').click()
                    ui.wait_semantics(customer, '已加入购物车')
                    merchant.locator('[data-view=settings]').click()
                    with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/store')) as closed:
                        merchant.locator('#toggleStore').click()
                    assert closed.value.ok and closed.value.json()['data']['open'] is False
                    start = time.monotonic(); ui.wait_semantics(customer, '门店未营业', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    ui.assert_semantics(customer, '香菜牛肉')
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '门店未营业')
                    assert customer.get_by_role('button', name='提交订单').is_disabled()
                    customer.get_by_role('button', name='主页').click()
                    with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/store')) as opened:
                        merchant.locator('#toggleStore').click()
                    assert opened.value.ok and opened.value.json()['data']['open'] is True
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and any('门店未营业' in label for label in ui.semantics_labels(customer)):
                        customer.wait_for_timeout(200)
                    assert not any('门店未营业' in label for label in ui.semantics_labels(customer))
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '提交订单')
                    with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as submitted:
                        customer.get_by_role('button', name='提交订单').click()
                    assert submitted.value.ok, submitted.value.text()
                    order = submitted.value.json()['data']
                    assert order['amount']['total'] == 500 and order['table']['name'] == '3号桌'
                    assert order['items'][0]['specs'] == ['微辣']
                    ui.wait_semantics(customer, '等待商家接单')
                    merchant.locator('[data-view=orders]').click(); merchant.locator('#refreshOrders').click()
                    reject = merchant.locator('[data-act=reject][data-id="' + order['orderId'] + '"]')
                    reject.wait_for(); reject.click()
                    merchant.locator('.sheet.show [data-reason="其他"]').click()
                    merchant.locator('.sheet.show #rejectOther').fill('验收原因：食材不足')
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/reject')) as rejected:
                        merchant.locator('.sheet.show #confirmReject').click()
                    assert rejected.value.ok, rejected.value.text()
                    start = time.monotonic(); ui.wait_semantics(customer, '验收原因：食材不足', timeout_ms=10000)
                    assert time.monotonic() - start < 10

                    # 再下一笔有效堂食，结账页不能把已拒单计入合计。
                    customer.get_by_role('button', name='主页').click()
                    ui.wait_semantics(customer, '加购香菜牛肉')
                    customer.get_by_role('button', name='加购香菜牛肉').click()
                    ui.wait_semantics(customer, '请先选择辣度')
                    customer.get_by_role('checkbox', name='微辣').click()
                    customer.get_by_role('button', name='加入购物车').click()
                    ui.wait_semantics(customer, '已加入购物车')
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '提交订单')
                    with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as second:
                        customer.get_by_role('button', name='提交订单').click()
                    assert second.value.ok, second.value.text()
                    active = second.value.json()['data']
                    assert active['amount']['total'] == 500
                    ui.wait_semantics(customer, '等待商家接单')
                    merchant.locator('#refreshOrders').click()
                    accept = merchant.locator('[data-act=accept][data-id="' + active['orderId'] + '"]')
                    accept.wait_for()
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/accept')) as accepted:
                        accept.click()
                    assert accepted.value.ok, accepted.value.text()
                    assert accepted.value.json()['data']['status'] == 'cooking'
                    ui.wait_semantics(customer, '商家正在制作', timeout_ms=10000)
                    customer.get_by_role('button', name='主页').click()
                    customer.get_by_role('tab', name='订单').click()
                    # 桌面浏览器的悬停提示覆盖底部按钮；移开鼠标后按手机端交互核验。
                    customer.mouse.move(0, 0)
                    customer.wait_for_timeout(800)
                    ui.wait_semantics(customer, '有效订单合计')
                    ui.assert_semantics(customer, '¥5')
                    assert not any('¥10' in label for label in ui.semantics_labels(customer))
                    evidence = os.environ.get('SOMNIA_TEST_EVIDENCE_DIR')
                    if evidence:
                        customer.screenshot(path=str(Path(evidence) / 'checkout.png'))
                    with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/service-calls')) as called:
                        customer.get_by_role('button', name='结账').click()
                    assert called.value.ok, called.value.text()
                    call = called.value.json()['data']
                    assert call['kind'] == 'bill' and call['table']['name'] == '3号桌'
                    merchant.locator('[data-view=calls]').click()
                    resolve = merchant.locator('[data-resolve-call="' + call['id'] + '"]')
                    resolve.wait_for(timeout=15000)
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/resolve')) as resolved:
                        resolve.click()
                    assert resolved.value.ok and resolved.value.json()['data']['status'] == 'resolved'
                    customer_context.close(); merchant_context.close()
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

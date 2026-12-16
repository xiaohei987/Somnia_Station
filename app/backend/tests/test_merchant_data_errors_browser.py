"""Browser checks for loading failures without conflating errors with empty data."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("in_app", [False, True], ids=["browser", "android"])
def test_menu_and_tables_failure_and_retry_for_both_accounts(in_app):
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
                for username, password in (('manager', 'manager123'), ('test', 'test123?')):
                    ua = 'Mozilla/5.0 (Linux; Android 14) SomniaStationApp/1.0' if in_app else None
                    context = browser.new_context(user_agent=ua, viewport={'width': 320, 'height': 700}, service_workers='block')
                    page = context.new_page(); page.goto(base + '/m/')
                    page.locator('#username').wait_for()
                    assert page.locator('.welcome .kitchen').is_visible() == in_app
                    assert page.evaluate("Array.from(document.styleSheets).some(s => s.href?.includes('/android.css'))") == in_app
                    assert 'maximum-scale' not in page.locator('meta[name=viewport]').get_attribute('content')
                    assert page.locator('#password').get_attribute('type') == 'password'
                    page.locator('#username').fill(username); page.locator('#password').fill('wrong-password')
                    page.locator('#doLogin').click(); page.get_by_text('账号或密码错误').wait_for()
                    page.locator('#username').fill(username); page.locator('#password').fill(password)
                    page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                    assert page.locator('#orderSeg [data-metric]').count() == (5 if in_app else 0)
                    if in_app:
                        assert page.locator('.tabbar').evaluate(
                            "nav => nav.offsetWidth === innerWidth && nav.getBoundingClientRect().bottom === innerHeight")
                        assert page.locator('.tabbar button').evaluate_all(
                            "buttons => buttons.every(b => b.offsetWidth >= 44 && b.offsetHeight >= 44)")
                        page.locator('[data-metric=cooking]').click()
                        page.locator('[data-tab=cooking][aria-pressed=true]').wait_for()
                        page.locator('#pendingPill').click()
                        page.locator('[data-tab=pending_accept][aria-pressed=true]').wait_for()
                    def fail(route):
                        route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"服务不可用"}')
                    context.route('**/api/v1/merchant/dishes', fail)
                    page.locator('[data-view=dishes]').click()
                    page.get_by_role('alert').get_by_text('菜品加载失败：服务不可用').wait_for()
                    assert page.get_by_text('没有匹配的菜品').count() == 0
                    assert page.get_by_text('菜品数量未知').count() == 1
                    assert page.locator('#addDishBtn').is_disabled()
                    context.unroute('**/api/v1/merchant/dishes', fail)
                    page.locator('#retryDishes').click(); page.locator('.dish-row').first.wait_for()
                    assert page.locator('#retryDishes').count() == 0
                    if in_app:
                        page.set_viewport_size({'width': 390, 'height': 780})
                        first = page.locator('.catalog .dish-row').first
                        assert first.locator('[aria-pressed=true]').count() == 1
                        first.locator('.info').click()
                        page.locator('.sheet.show [data-sheet-close]').click()
                        page.locator('.sheet.show').wait_for(state='hidden')
                        page.locator('#multiSelectBtn').click()
                        first.locator('.info').click()
                        assert first.locator('[data-check]').is_checked()
                        page.locator('#batchCancelBtn').click()
                        page.set_viewport_size({'width': 320, 'height': 700})
                    context.route('**/api/v1/merchant/dishes', fail)
                    page.locator('[data-view=orders]').click(); page.locator('[data-view=dishes]').click()
                    page.get_by_role('alert').get_by_text('刷新失败，显示的是上次结果：服务不可用').wait_for()
                    assert page.locator('.dish-row').count() > 0
                    context.unroute('**/api/v1/merchant/dishes', fail)
                    page.locator('#retryDishes').click(); page.wait_for_function("!document.querySelector('#retryDishes')")
                    context.route('**/api/v1/merchant/tables', fail)
                    page.locator('[data-view=tables]').click()
                    page.get_by_role('alert').get_by_text('刷新失败，显示的是上次结果：服务不可用').wait_for()
                    assert page.locator('.table-card').count() > 0
                    context.unroute('**/api/v1/merchant/tables', fail)
                    page.locator('#retryTables').click(); page.wait_for_function("!document.querySelector('#retryTables')")
                    assert page.locator('.page-heading #addTableBtn').is_visible() == in_app
                    if in_app:
                        for width in (320, 375, 768):
                            page.set_viewport_size({'width': width, 'height': 700})
                            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                            assert page.locator('.table-card').first.locator('button').evaluate_all(
                                "buttons => buttons.length === 5 && buttons.every(b => b.offsetWidth >= 44 && b.offsetHeight >= 44)")
                        page.locator('#addTableBtn').click()
                        page.locator('.sheet.show [data-sheet-close]').click()
                        page.locator('.sheet.show').wait_for(state='hidden')
                        page.set_viewport_size({'width': 320, 'height': 700})
                    context.route('**/api/v1/merchant/store', fail)
                    page.locator('[data-view=settings]').click()
                    page.get_by_role('alert').get_by_text('门店设置刷新失败，显示的是上次结果：服务不可用').wait_for()
                    page.locator('#storeName').fill('尚未保存的修改')
                    context.unroute('**/api/v1/merchant/store', fail)
                    page.locator('#retryStore').click(); page.wait_for_function("!document.querySelector('#retryStore')")
                    assert page.locator('#storeName').input_value() == '尚未保存的修改'
                    context.close()
                browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

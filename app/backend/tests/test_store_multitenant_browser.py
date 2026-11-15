"""Three isolated stores through merchant/tester H5 and the real Flutter Web build."""
import importlib.util
import os
from pathlib import Path
import socket
import sqlite3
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


def test_three_store_customer_and_workbench_isolation():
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
            conn = sqlite3.connect(Path(directory) / 'somnia.db')
            conn.row_factory = sqlite3.Row
            try:
                test_store = 'somnia_isolated_test_store'
                test_table = conn.execute('SELECT id,table_code FROM dining_tables WHERE store_id=? ORDER BY sort LIMIT 1', (test_store,)).fetchone()
                test_dish = conn.execute("SELECT id FROM dishes WHERE store_id=? AND status='on' LIMIT 1", (test_store,)).fetchone()['id']
                stamp = '2026-11-07T00:00:00Z'
                conn.execute("INSERT INTO stores (id,name,created_at,updated_at) VALUES ('store-b','乙门店',?,?)", (stamp, stamp))
                conn.execute("INSERT INTO staff (id,store_id,username,password_hash,display_name,role,active,created_at) SELECT 'staff-b','store-b','manager-b',password_hash,'乙商家','manager',1,? FROM staff WHERE username='manager'", (stamp,))
                conn.execute("INSERT INTO dining_tables (id,store_id,name,table_code,created_at,updated_at) VALUES ('table-b','store-b','乙专属桌','b-table-code',?,?)", (stamp, stamp))
                conn.execute("INSERT INTO categories (id,store_id,name,created_at,updated_at) VALUES ('category-b','store-b','乙分类',?,?)", (stamp, stamp))
                conn.execute("INSERT INTO dishes (id,store_id,category_id,name,price_cents,image,description,created_at,updated_at) VALUES ('dish-b','store-b','category-b','乙专属菜',730,'/images/menu/fish1.jpg','乙描述',?,?)", (stamp, stamp))
                conn.execute("UPDATE stores SET name='甲门店' WHERE id='s01'")
                conn.execute("UPDATE dining_tables SET enabled=0 WHERE store_id='s01' AND table_code!='t-a1b2c3'")
                conn.execute("UPDATE dining_tables SET name='甲专属桌' WHERE table_code='t-a1b2c3'")
                conn.execute("UPDATE dishes SET status='off' WHERE store_id='s01' AND id!='d3001'")
                conn.execute("UPDATE dishes SET name='甲专属菜',price_cents=510,image='/images/menu/beef1.jpg',description='甲描述',specs_json='[]',skus_json='[]' WHERE id='d3001'")
                conn.execute("UPDATE stores SET name='测试丙门店' WHERE id=?", (test_store,))
                conn.execute('UPDATE dining_tables SET enabled=0 WHERE store_id=? AND id!=?', (test_store, test_table['id']))
                conn.execute("UPDATE dining_tables SET name='丙专属桌' WHERE id=?", (test_table['id'],))
                conn.execute("UPDATE dishes SET status='off' WHERE store_id=? AND id!=?", (test_store, test_dish))
                conn.execute("UPDATE dishes SET name='丙专属菜',price_cents=930,image='/images/menu/chive1.jpg',description='丙描述',specs_json='[]',skus_json='[]' WHERE id=?", (test_dish,))
                conn.commit()
                stores = [
                    ('manager', 'manager123', 't-a1b2c3', '甲门店', '甲专属桌', '甲专属菜', '¥5.10', '/images/menu/beef1.jpg'),
                    ('manager-b', 'manager123', 'b-table-code', '乙门店', '乙专属桌', '乙专属菜', '¥7.30', '/images/menu/fish1.jpg'),
                    ('test', 'test123?', test_table['table_code'], '测试丙门店', '丙专属桌', '丙专属菜', '¥9.30', '/images/menu/chive1.jpg'),
                ]
            finally:
                conn.close()
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    for username, password, code, store, table, dish, price, image in stores:
                        merchant_context = browser.new_context(service_workers='block')
                        merchant = merchant_context.new_page()
                        merchant.on('dialog', lambda dialog: dialog.accept())
                        merchant.goto(base + '/m/')
                        merchant.locator('#username').fill(username); merchant.locator('#password').fill(password)
                        merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                        merchant.locator('[data-view=tables]').click()
                        merchant.locator('.table-card', has_text=table).wait_for()
                        for _, _, _, _, foreign_table, _, _, _ in stores:
                            if foreign_table != table:
                                assert merchant.locator('.table-card', has_text=foreign_table).count() == 0
                        merchant.locator('[data-view=dishes]').click()
                        merchant.locator('.dish-row .info', has_text=dish).wait_for()
                        for _, _, _, _, _, foreign_dish, _, _ in stores:
                            if foreign_dish != dish:
                                assert merchant.locator('.dish-row .info', has_text=foreign_dish).count() == 0
                        if username == 'test':
                            assert merchant.locator('[data-view=test]').count() == 1
                        customer_context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                        customer = customer_context.new_page()
                        image_responses = []
                        customer.on('response', lambda response: image_responses.append((response.url, response.status)) if '/images/menu/' in response.url else None)
                        customer.goto(base + '/t/' + code, wait_until='domcontentloaded')
                        ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                        customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                        ui.wait_semantics(customer, dish, timeout_ms=30000)
                        ui.assert_semantics(customer, store, table, dish, price)
                        for _, _, _, other_store, _, foreign_dish, _, _ in stores:
                            if other_store != store:
                                assert not any(foreign_dish in label for label in ui.semantics_labels(customer))
                        customer.get_by_role('tab', name='餐桌号').click()
                        ui.wait_semantics(customer, table)
                        for _, _, _, _, foreign_table, _, _, _ in stores:
                            if foreign_table != table:
                                assert not any(foreign_table in label for label in ui.semantics_labels(customer))
                        assert any(url.endswith(image) and status == 200 for url, status in image_responses), image_responses

                        # 商家/测试员工作台的桌台变更反映在已打开的顾客选桌页。
                        merchant.locator('[data-view=tables]').click()
                        merchant.locator('#addTableBtn').click()
                        added_name = table + '新增'
                        merchant.locator('#tableName').fill(added_name)
                        with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/merchant/tables')) as created:
                            merchant.locator('#saveTable').click()
                        assert created.value.ok, created.value.text()
                        created_id = created.value.json()['data']['id']
                        start = time.monotonic(); ui.wait_semantics(customer, added_name, timeout_ms=10000)
                        assert time.monotonic() - start < 10
                        card = merchant.locator('.table-card').filter(has_text=added_name)
                        card.locator('[data-edit-table]').click()
                        renamed_name = table + '改名'
                        merchant.locator('#tableName').fill(renamed_name)
                        with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/tables/' + created_id)) as renamed:
                            merchant.locator('#saveTable').click()
                        assert renamed.value.ok, renamed.value.text()
                        start = time.monotonic(); ui.wait_semantics(customer, renamed_name, timeout_ms=10000)
                        assert time.monotonic() - start < 10
                        card = merchant.locator('.table-card').filter(has_text=renamed_name)
                        card.locator('[data-edit-table]').click(); merchant.locator('#tableEnabled').uncheck()
                        with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/tables/' + created_id)) as disabled:
                            merchant.locator('#saveTable').click()
                        assert disabled.value.ok, disabled.value.text()
                        deadline = time.monotonic() + 10
                        while time.monotonic() < deadline and any(renamed_name in label for label in ui.semantics_labels(customer)):
                            customer.wait_for_timeout(200)
                        assert not any(renamed_name in label for label in ui.semantics_labels(customer))
                        card.locator('[data-edit-table]').click(); merchant.locator('#tableEnabled').check()
                        with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/tables/' + created_id)) as restored:
                            merchant.locator('#saveTable').click()
                        assert restored.value.ok, restored.value.text()
                        start = time.monotonic(); ui.wait_semantics(customer, renamed_name, timeout_ms=10000)
                        assert time.monotonic() - start < 10
                        customer.get_by_role('tab', name='主页').click()
                        ui.wait_semantics(customer, dish)
                        merchant.locator('[data-view=dishes]').click()
                        dish_row = merchant.locator('.dish-row').filter(has=merchant.locator('.info', has_text=dish))
                        dish_id = dish_row.get_attribute('data-dish')
                        dish_row.locator('.info').click()
                        editor = merchant.get_by_role('dialog', name='编辑菜品')
                        renamed_dish = dish + '改名'
                        editor.locator('#dishName').fill(renamed_dish)
                        with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/dishes/' + dish_id)) as dish_changed:
                            editor.locator('#saveDish').click()
                        assert dish_changed.value.ok, dish_changed.value.text()
                        start = time.monotonic(); ui.wait_semantics(customer, renamed_dish, timeout_ms=10000)
                        assert time.monotonic() - start < 10
                        merchant.locator('.dish-row .info', has_text=renamed_dish).click()
                        editor = merchant.get_by_role('dialog', name='编辑菜品')
                        editor.locator('#dishName').fill(dish)
                        with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/dishes/' + dish_id)) as dish_restored:
                            editor.locator('#saveDish').click()
                        assert dish_restored.value.ok, dish_restored.value.text()
                        ui.wait_semantics(customer, dish, timeout_ms=10000)
                        customer_context.close(); merchant_context.close()

                    # 同一浏览器重新扫码到其他门店，购物车和订单按桌台会话隔离。
                    context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                    page = context.new_page()
                    page.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(page, '请选择用餐方式', timeout_ms=60000)
                    page.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(page, '甲专属菜')
                    page.get_by_role('button', name='加购甲专属菜').click()
                    ui.wait_semantics(page, '已加入购物车')
                    page.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(page, '提交订单')
                    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as submitted:
                        page.get_by_role('button', name='提交订单').click()
                    assert submitted.value.ok, submitted.value.text()
                    order_id = submitted.value.json()['data']['orderId']
                    ui.wait_semantics(page, '等待商家接单')
                    page.get_by_role('button', name='主页').click()
                    ui.wait_semantics(page, '甲专属菜')
                    page.get_by_role('button', name='加购甲专属菜').click()
                    ui.wait_semantics(page, '已加入购物车')
                    page.goto(base + '/t/b-table-code', wait_until='domcontentloaded')
                    ui.wait_semantics(page, '请选择用餐方式', timeout_ms=60000)
                    page.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(page, '乙专属菜')
                    ui.assert_semantics(page, '购物车是空的')
                    page.get_by_role('tab', name='订单').click()
                    ui.wait_semantics(page, '还没有订单')
                    assert not any(order_id in label for label in ui.semantics_labels(page))
                    page.get_by_role('tab', name='主页').click()
                    page.get_by_role('button', name='加购乙专属菜').click()
                    ui.wait_semantics(page, '已加入购物车')
                    page.goto(base + '/t/' + stores[2][2], wait_until='domcontentloaded')
                    ui.wait_semantics(page, '请选择用餐方式', timeout_ms=60000)
                    page.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(page, '丙专属菜')
                    ui.assert_semantics(page, '购物车是空的')
                    page.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(page, '甲专属菜', timeout_ms=60000)
                    ui.assert_semantics(page, '¥5.10')
                    page.get_by_role('button', name='打开购物车').click()
                    ui.assert_semantics(page, '甲专属菜')
                    assert not any('乙专属菜' in label for label in ui.semantics_labels(page))
                    context.close()
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

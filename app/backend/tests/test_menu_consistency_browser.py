"""Merchant menu edits reflected in an already open Flutter page and cart."""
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


def test_menu_crud_cart_and_customer_sync():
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
            try:
                conn.execute("UPDATE dishes SET status='off' WHERE store_id='s01'")
                conn.commit()
            finally:
                conn.close()
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    merchant_context = browser.new_context(service_workers='block')
                    merchant = merchant_context.new_page()
                    merchant.on('dialog', lambda dialog: dialog.accept())
                    merchant.goto(base + '/m/')
                    merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                    merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                    merchant.locator('[data-view=dishes]').click()
                    customer_context = browser.new_context(viewport={'width':390,'height':844}, service_workers='block')
                    customer = customer_context.new_page(); image_responses = []
                    customer.on('response', lambda response: image_responses.append((response.url, response.status)) if '/uploads/' in response.url else None)
                    customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                    customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(customer, '菜单准备中')
                    merchant.locator('#manageCategories').click()
                    new_category = merchant.locator('.sheet.show .category-edit[data-category-id=""]')
                    new_category.locator('.category-name').fill('联调分类')
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/merchant/categories')) as category_response:
                        new_category.locator('[data-category-action=save]').click()
                    assert category_response.value.ok, category_response.value.text()
                    category_id = category_response.value.json()['data']['id']
                    merchant.wait_for_function("Array.from(document.querySelectorAll('.sheet.show .category-name')).some(x => x.value === '联调分类')")
                    merchant.locator('.sheet.show [data-category-close]').click()
                    merchant.locator('#addDishBtn').click()
                    editor = merchant.locator('.sheet.show')
                    editor.locator('#dishName').fill('联调菜品')
                    editor.locator('#dishPrice').fill('3.40')
                    editor.locator('#dishCategory').select_option(label='联调分类')
                    editor.locator('#dishDesc').fill('联调初始描述')
                    editor.locator('#dishImage').set_input_files(str(ROOT.parent.parent / 'web' / 'web' / 'images' / 'menu' / 'beef1.jpg'))
                    merchant.get_by_text('图片已上传').wait_for()
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/merchant/dishes')) as created:
                        editor.locator('#saveDish').click()
                    assert created.value.ok, created.value.text()
                    created_dish = created.value.json()['data']; dish_id = created_dish['id']; image = created_dish['image']
                    start = time.monotonic(); ui.wait_semantics(customer, '联调菜品', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    ui.assert_semantics(customer, '联调分类', '联调初始描述', '¥3.40')
                    customer.wait_for_timeout(500)
                    thumbnail = {'x': 112, 'y': 221, 'width': 68, 'height': 68}
                    before_image = customer.screenshot(clip=thumbnail)
                    evidence_dir = os.environ.get('SOMNIA_TEST_EVIDENCE_DIR')
                    if evidence_dir:
                        customer.screenshot(path=str(Path(evidence_dir) / 'menu-before.png'))
                    assert any(url.endswith(image) and status == 200 for url, status in image_responses), image_responses
                    customer.get_by_role('button', name='加购联调菜品').click()
                    ui.wait_semantics(customer, '已加入购物车')
                    # 售罄、恢复、下架均从工作台操作，购物车行应保留且禁止提交。
                    row = merchant.locator('.dish-row[data-dish="' + dish_id + '"]')
                    row.wait_for()
                    customer.get_by_role('button', name='打开购物车').click()
                    for status in ('soldout', 'off'):
                        with merchant.expect_response(lambda r: r.request.method == 'PATCH' and r.url.endswith('/dishes/' + dish_id + '/status')) as changed:
                            row.locator('[data-set="' + status + '"]').click()
                        assert changed.value.ok, changed.value.text()
                        start = time.monotonic(); ui.wait_semantics(customer, '不可售或规格失效', timeout_ms=10000)
                        assert time.monotonic() - start < 10
                        if status == 'soldout':
                            customer.get_by_role('button', name='返回修改').click()
                            customer.get_by_role('button', name='去结算').click()
                            ui.wait_semantics(customer, '购物车中含已售罄菜品')
                            assert customer.get_by_role('button', name='提交订单').is_disabled()
                            customer.get_by_role('button', name='主页').click()
                            ui.wait_semantics(customer, '联调菜品')
                            customer.get_by_role('button', name='打开购物车').click()
                            ui.wait_semantics(customer, '不可售或规格失效')
                        with merchant.expect_response(lambda r: r.request.method == 'PATCH' and r.url.endswith('/dishes/' + dish_id + '/status')) as restored:
                            row.locator('[data-set="on"]').click()
                        assert restored.value.ok, restored.value.text()
                        deadline = time.monotonic() + 10
                        while time.monotonic() < deadline and any('不可售或规格失效' in x for x in ui.semantics_labels(customer)):
                            customer.wait_for_timeout(200)
                        assert not any('不可售或规格失效' in x for x in ui.semantics_labels(customer))
                    customer.get_by_role('button', name='返回修改').click()
                    row.locator('.info').click(); editor = merchant.get_by_role('dialog', name='编辑菜品')
                    editor.locator('#dishName').fill('联调新名称')
                    editor.locator('#dishDesc').fill('联调新描述')
                    editor.locator('#dishPrice').fill('4.20')
                    editor.locator('#dishImage').set_input_files(str(ROOT.parent.parent / 'web' / 'web' / 'images' / 'menu' / 'fish1.jpg'))
                    merchant.get_by_text('图片已上传').wait_for()
                    with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/dishes/' + dish_id)) as updated:
                        editor.locator('#saveDish').click()
                    assert updated.value.ok, updated.value.text()
                    new_image = updated.value.json()['data']['image']
                    assert new_image != image
                    start = time.monotonic(); ui.wait_semantics(customer, '联调新名称', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    ui.assert_semantics(customer, '联调新描述', '¥4.20')
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and not any(url.endswith(new_image) and status == 200 for url, status in image_responses):
                        customer.wait_for_timeout(200)
                    assert any(url.endswith(new_image) and status == 200 for url, status in image_responses)
                    customer.wait_for_timeout(500)
                    assert customer.screenshot(clip=thumbnail) != before_image
                    if evidence_dir:
                        customer.screenshot(path=str(Path(evidence_dir) / 'menu-after.png'))
                    customer.get_by_role('button', name='打开购物车').click()
                    ui.wait_semantics(customer, '新价')
                    ui.assert_semantics(customer, '原价', '¥3.40', '¥4.20')
                    customer.get_by_role('button', name='确认新价格').click()
                    customer.get_by_role('button', name='返回修改').click()
                    merchant.locator('#manageCategories').click()
                    category = merchant.locator('.sheet.show .category-edit[data-category-id="' + category_id + '"]')
                    category.locator('.category-name').fill('联调新分类')
                    with merchant.expect_response(lambda r: r.request.method == 'PUT' and r.url.endswith('/api/v1/merchant/categories/' + category_id)) as renamed:
                        category.locator('[data-category-action=save]').click()
                    assert renamed.value.ok, renamed.value.text()
                    start = time.monotonic(); ui.wait_semantics(customer, '联调新分类', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    # 删除分类会下架其菜，购物车保留失效行。
                    with merchant.expect_response(lambda r: r.request.method == 'DELETE' and r.url.endswith('/api/v1/merchant/categories/' + category_id)) as removed:
                        category.locator('[data-category-action=delete]').click()
                    assert removed.value.ok, removed.value.text()
                    customer.get_by_role('button', name='打开购物车').click()
                    ui.wait_semantics(customer, '不可售或规格失效', timeout_ms=10000)
                    ui.assert_semantics(customer, '联调新名称')
                    customer.get_by_role('button', name='减少联调新名称数量').click()
                    customer.mouse.click(10, 70)
                    merchant.locator('.sheet.show [data-category-close]').click()
                    merchant.locator('#addDishBtn').click(); editor = merchant.locator('.sheet.show')
                    editor.locator('#dishName').fill('删除验证菜')
                    editor.locator('#dishPrice').fill('2.50')
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/merchant/dishes')) as second:
                        editor.locator('#saveDish').click()
                    assert second.value.ok, second.value.text()
                    second_id = second.value.json()['data']['id']
                    ui.wait_semantics(customer, '删除验证菜', timeout_ms=10000)
                    customer.get_by_role('button', name='加购删除验证菜').click()
                    ui.wait_semantics(customer, '已加入购物车')
                    second_row = merchant.locator('.dish-row[data-dish="' + second_id + '"]')
                    customer.get_by_role('button', name='打开购物车').click()
                    with merchant.expect_response(lambda r: r.request.method == 'DELETE' and r.url.endswith('/api/v1/merchant/dishes/' + second_id)) as deleted:
                        second_row.locator('[data-del]').click()
                    assert deleted.value.ok, deleted.value.text()
                    ui.wait_semantics(customer, '不可售或规格失效', timeout_ms=10000)
                    ui.assert_semantics(customer, '删除验证菜')
                    customer_context.close(); merchant_context.close()
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()

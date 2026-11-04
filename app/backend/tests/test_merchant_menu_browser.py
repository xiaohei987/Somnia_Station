"""Merchant menu validation and category workflows against an isolated backend."""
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


def main():
    with tempfile.TemporaryDirectory() as data_dir:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT,
                                  env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try: urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close(); break
                except Exception:
                    if server.poll() is not None: raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else: raise RuntimeError('backend did not start')
            with sync_playwright() as p:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                ctx = browser.new_context(service_workers='block'); page = ctx.new_page(); errors = []; confirms = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', lambda dialog: (confirms.append(dialog.message), dialog.accept()))
                page.goto(base + '/m/'); page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=dishes]').click(); page.locator('#manageCategories').click()
                new_category = page.locator('.sheet.show .category-edit[data-category-id=""]')
                new_category.locator('.category-name').fill('验收分类'); new_category.locator('.category-sort').fill('3')
                new_category.locator('[data-category-action=save]').click()
                page.wait_for_function("Array.from(document.querySelectorAll('.sheet.show .category-name')).some(x => x.value === '验收分类')")
                page.locator('.sheet.show [data-category-close]').click(); page.locator('#addDishBtn').click()
                page.locator('.sheet.show #dishName').fill('精确价格菜'); page.locator('.sheet.show #dishCategory').select_option(label='验收分类')
                page.locator('.sheet.show #dishPrice').fill('1.234'); page.locator('.sheet.show #saveDish').click()
                page.get_by_text('请输入非负价格，最多两位小数').wait_for()
                page.locator('.sheet.show #dishPrice').fill('0.29'); page.locator('.sheet.show #saveDish').click()
                page.locator('.dish-row .info', has_text='精确价格菜').wait_for()
                token = page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                headers = {'Authorization': 'Bearer ' + token}
                dishes = ctx.request.get(base + '/api/v1/merchant/dishes', headers=headers).json()['data']['list']
                dish = next(item for item in dishes if item['name'] == '精确价格菜')
                assert dish['price'] == 29
                page.locator('#dishSearch').fill('精确价格'); page.locator('#applyDishFilter').click()
                assert page.locator('.dish-row').count() == 1
                page.locator('#dishSearch').fill(''); page.locator('#applyDishFilter').click()
                page.locator('#manageCategories').click()
                row = page.locator('.sheet.show .category-edit').filter(has=page.locator('.category-name[value="验收分类"]'))
                row.locator('[data-category-action=delete]').click()
                page.wait_for_function("!Array.from(document.querySelectorAll('.sheet.show .category-name')).some(x => x.value === '验收分类')")
                assert any('菜品将全部下架' in item for item in confirms)
                updated = ctx.request.get(base + '/api/v1/merchant/dishes', headers=headers).json()['data']['list']
                assert next(item for item in updated if item['id'] == dish['id'])['status'] == 'off'
                page.locator('.sheet.show [data-category-close]').click()
                page.locator('.dish-row .info', has_text='精确价格菜').wait_for()
                staff = browser.new_context(service_workers='block'); employee = staff.new_page(); employee.goto(base + '/m/')
                employee.locator('#username').fill('staff'); employee.locator('#password').fill('staff123'); employee.locator('#doLogin').click()
                employee.locator('#logoutBtn').wait_for(); employee.locator('[data-view=dishes]').click(); employee.locator('.dish-row .info').first.wait_for()
                assert employee.locator('#manageCategories').count() == 0
                employee.locator('.dish-row .info').first.click(); assert employee.locator('.sheet.show #deleteDish').count() == 0
                staff_token = employee.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                staff_headers = {'Authorization': 'Bearer ' + staff_token}
                assert staff.request.delete(base + '/api/v1/merchant/dishes/' + dish['id'], headers=staff_headers).json()['code'] == 4030
                assert staff.request.post(base + '/api/v1/merchant/categories', headers=staff_headers, data={'name': '越权'}).json()['code'] == 4030
                assert not errors, errors
                browser.close(); print('PASS: category CRUD, exact prices, search, deletion effects and staff permissions')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

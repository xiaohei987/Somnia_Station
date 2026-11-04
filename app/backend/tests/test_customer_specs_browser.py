"""商家手机浏览器配置规格并通过真实 API 验证，使用临时数据库。"""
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
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = 'http://127.0.0.1:' + str(port)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close()
                    break
                except Exception:
                    if server.poll() is not None:
                        raise RuntimeError('Backend stopped before test')
                    time.sleep(.1)
            else:
                raise RuntimeError('Backend did not start')
            with sync_playwright() as playwright:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                executable = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = playwright.chromium.launch(headless=True, **({'executable_path': executable} if executable else {}))
                page = browser.new_page(viewport={'width': 390, 'height': 844}, service_workers='block')
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('response', lambda response: errors.append(str(response.status) + ' ' + response.url) if response.status >= 400 else None)
                page.goto(base + '/m/')
                page.wait_for_timeout(500)
                page.locator('#username').fill('manager')
                page.locator('#password').fill('manager123')
                with page.expect_response('**/api/v1/auth/merchant/login') as login_result:
                    page.locator('#doLogin').click()
                assert login_result.value.status == 200, login_result.value.text()
                try:
                    page.locator('#refreshOrders').wait_for(timeout=7000)
                except Exception:
                    raise AssertionError('启动失败：' + page.locator('body').inner_text() + ' / ' + str(errors))
                page.wait_for_timeout(500)
                try:
                    page.locator('[data-view="dishes"]').click(timeout=7000)
                except Exception:
                    raise AssertionError('登录后未进入工作台：' + page.locator('body').inner_text() + ' / ' + str(errors))
                page.locator('#addDishBtn').click()
                page.locator('#dishName').fill('浏览器规格菜')
                page.locator('#dishPrice').fill('58')
                page.locator('[data-spec-action="add-group"]').click()
                page.locator('[data-spec="group-name"]').fill('份量')
                page.locator('[data-spec="group-name"]').press('Tab')
                page.locator('[data-spec="option-name"]').fill('小份')
                page.locator('[data-spec="option-name"]').press('Tab')
                page.locator('[data-spec-action="add-option"]').click()
                page.locator('[data-spec="option-name"]').nth(1).fill('大份')
                page.locator('[data-spec="option-name"]').nth(1).press('Tab')
                page.locator('[data-spec="option-price"]').nth(1).fill('5')
                page.locator('[data-spec="option-price"]').nth(1).press('Tab')
                page.locator('#saveDish').click()
                try:
                    page.locator('.dish-row .info', has_text='浏览器规格菜').wait_for(timeout=7000)
                except Exception:
                    raise AssertionError('保存菜品失败：' + page.locator('body').inner_text() + ' / ' + str(errors))
                menu = page.request.get(base + '/api/v1/menu').json()['data']['categories']
                dish = next(d for c in menu for d in c['dishes'] if d['name'] == '浏览器规格菜')
                assert sorted(s['price'] for s in dish['skus']) == [5800, 6300]
                page.locator('.dish-row .info', has_text='浏览器规格菜').click()
                page.locator('[data-spec="available"]').nth(1).uncheck()
                page.locator('#saveDish').click()
                page.locator('#saveDish').wait_for(state='detached')
                menu = page.request.get(base + '/api/v1/menu').json()['data']['categories']
                updated = next(d for c in menu for d in c['dishes'] if d['name'] == '浏览器规格菜')
                assert len(updated['skus']) == 1 and updated['skus'][0]['price'] == 5800
                assert not errors, errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == '__main__':
    main()

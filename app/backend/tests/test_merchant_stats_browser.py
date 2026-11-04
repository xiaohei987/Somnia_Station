"""Merchant settings and statistics UI checks against an isolated backend."""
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
                ctx = browser.new_context(service_workers='block'); page = ctx.new_page(); errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/m/'); page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=stats]').click(); page.locator('#queryStats').wait_for()
                page.locator('#statsFrom').fill('2026-11-05'); page.locator('#statsTo').fill('2026-11-04')
                page.locator('#queryStats').click(); page.get_by_text('请选择有效日期，开始日期不能晚于结束日期').wait_for()
                page.locator('#statsFrom').fill('2026-10-01'); page.locator('#statsTo').fill('2026-10-05')
                page.locator('#queryStats').click(); page.get_by_text('当前结果：2026-10-01 至 2026-10-05').wait_for()
                page.get_by_text('该日期范围暂无订单').wait_for()
                def stats_unavailable(route):
                    route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"暂不可用"}')
                ctx.route('**/merchant/stats/revenue*', stats_unavailable)
                page.locator('#statsFrom').fill('2026-10-06'); page.locator('#statsTo').fill('2026-10-07')
                page.locator('#queryStats').click(); page.get_by_text('下方为上次查询结果', exact=False).wait_for()
                page.get_by_text('当前结果：2026-10-01 至 2026-10-05').wait_for()
                ctx.unroute('**/merchant/stats/revenue*', stats_unavailable)
                page.locator('#retryStats').click(); page.get_by_text('当前结果：2026-10-06 至 2026-10-07').wait_for()
                page.locator('[data-view=settings]').click(); page.locator('#saveStore').wait_for()
                page.locator('#storeDiners').fill('0'); page.locator('#saveStore').click()
                page.get_by_text('默认人数须为 1 至 20 的整数').wait_for()
                page.locator('#storeName').fill('测试门店'); page.locator('#storeDiners').fill('6')
                page.locator('#storeOpen').fill('17:00'); page.locator('#storeClose').fill('02:00')
                writes = []
                def save(route):
                    if route.request.method == 'PUT': writes.append(1); time.sleep(.3)
                    route.continue_()
                ctx.route('**/merchant/store', save)
                page.locator('#saveStore').evaluate('(button) => {button.click(); button.click();}')
                page.get_by_text('已保存', exact=True).wait_for(); assert len(writes) == 1
                ctx.unroute('**/merchant/store', save)
                page.locator('[data-view=orders]').click(); page.locator('[data-view=settings]').click()
                page.wait_for_function("document.querySelector('#storeName')?.value === '测试门店' && document.querySelector('#storeClose')?.value === '02:00'")
                def save_unavailable(route):
                    if route.request.method == 'PUT': route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"保存失败"}')
                    else: route.continue_()
                ctx.route('**/merchant/store', save_unavailable)
                page.locator('#storeName').fill('保留输入'); page.locator('#saveStore').click(); page.get_by_text('保存失败').wait_for()
                assert page.locator('#storeName').input_value() == '保留输入'
                staff = browser.new_context(service_workers='block'); employee = staff.new_page(); employee.goto(base + '/m/')
                employee.locator('#username').fill('staff'); employee.locator('#password').fill('staff123'); employee.locator('#doLogin').click()
                employee.locator('#logoutBtn').wait_for()
                assert employee.locator('[data-view=stats], [data-view=settings]').count() == 0
                token = employee.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                headers = {'Authorization': 'Bearer ' + token}
                assert staff.request.get(base + '/api/v1/merchant/stats/summary', headers=headers).json()['code'] == 4030
                assert staff.request.put(base + '/api/v1/merchant/store', headers=headers, data={'name': '越权'}).json()['code'] == 4030
                assert not errors, errors
                browser.close(); print('PASS: statistics ranges and errors; store validation, persistence and roles')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

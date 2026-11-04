"""Exercise merchant table workflows against a disposable backend."""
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
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                context = browser.new_context(service_workers='block')
                page = context.new_page(); errors = []; confirmations = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', lambda dialog: (confirmations.append(dialog.message), dialog.accept()))
                page.goto(base + '/m/')
                page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=tables]').click(); page.locator('#addTableBtn').click()
                page.locator('#tableName').fill('验收桌'); page.locator('#tableSeats').fill('51')
                page.locator('#saveTable').click(); page.get_by_text('座位数须为 1 至 50 的整数').wait_for()
                page.locator('#tableSeats').fill('6'); page.locator('#saveTable').click()
                page.get_by_text('桌台已创建').wait_for()
                card = page.locator('.table-card').filter(has_text='验收桌')
                card.wait_for(); assert '已启用' in card.inner_text() and '未完结 0 单' in card.inner_text()
                table_id = card.locator('[data-edit-table]').get_attribute('data-edit-table')
                token = page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                manager_headers = {'Authorization': 'Bearer ' + token}
                duplicate = context.request.post(base + '/api/v1/merchant/tables', headers=manager_headers,
                                                 data={'name': '验收桌', 'seats': 4}).json()
                assert duplicate['code'] == 1004
                card.locator('[data-edit-table]').click(); page.locator('#tableEnabled').uncheck()
                page.locator('#saveTable').click(); page.get_by_text('桌台已保存').wait_for()
                page.wait_for_function("Array.from(document.querySelectorAll('.table-card')).some(x => x.innerText.includes('验收桌') && x.innerText.includes('已停用'))")
                assert any('未完结订单' in text for text in confirmations)
                card.locator('[data-edit-table]').click(); page.locator('.sheet.show #tableEnabled').check(); page.locator('#saveTable').click()
                page.wait_for_function("Array.from(document.querySelectorAll('.table-card')).some(x => x.innerText.includes('验收桌') && x.innerText.includes('已启用'))")
                card.locator('[data-release]').click(); page.get_by_text('桌台已释放').wait_for()
                assert any('未完结订单' in text and '释放' in text for text in confirmations)
                card.locator('[data-qr]').click(); page.locator('#regenerateQr').wait_for()
                old_code = page.locator('#qrUrl').inner_text().rsplit('/', 1)[-1]
                page.locator('#regenerateQr').click(); page.get_by_text('桌台码已更换，请保存并重新打印').wait_for()
                new_code = page.locator('#qrUrl').inner_text().rsplit('/', 1)[-1]
                assert old_code != new_code
                assert context.request.get(base + '/api/v1/tables/' + old_code).json()['code'] != 0
                assert context.request.get(base + '/api/v1/tables/' + new_code).json()['code'] == 0
                assert any('旧二维码立即失效' in text for text in confirmations)
                staff = browser.new_context(service_workers='block'); employee = staff.new_page()
                employee.goto(base + '/m/'); employee.locator('#username').fill('staff'); employee.locator('#password').fill('staff123')
                employee.locator('#doLogin').click(); employee.locator('#logoutBtn').wait_for()
                employee.locator('[data-view=tables]').click(); employee.locator('.table-card').first.wait_for()
                assert employee.locator('#addTableBtn').count() == 0
                assert employee.locator('[data-edit-table], [data-qr]').count() == 0
                assert employee.locator('[data-release]').count() > 0
                employee_token = employee.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                employee_headers = {'Authorization': 'Bearer ' + employee_token}
                assert staff.request.put(base + '/api/v1/merchant/tables/' + table_id,
                                         headers=employee_headers, data={'name': '越权'}).json()['code'] == 4030
                assert staff.request.post(base + '/api/v1/merchant/tables/' + table_id + '/qrcode/regenerate',
                                          headers=employee_headers).json()['code'] == 4030
                assert not errors, errors
                browser.close(); print('PASS: table validation, edit, release, QR rotation and roles')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

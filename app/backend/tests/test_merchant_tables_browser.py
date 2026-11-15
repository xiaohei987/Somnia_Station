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
                # F-M014：结算按钮位于操作区首位；无活跃会话时空闲桌置灰
                assert card.locator('.acts button').first.get_attribute('data-settle')
                assert card.locator('.acts button[data-settle]').is_disabled()
                table_id = card.locator('[data-edit-table]').get_attribute('data-edit-table')
                token = page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                manager_headers = {'Authorization': 'Bearer ' + token}
                context.request.put(base + '/api/v1/merchant/store', headers=manager_headers,
                                    data={'openTime': '00:00', 'closeTime': '23:59'})
                for seats in (2, 4, 8, 12):
                    result = context.request.post(base + '/api/v1/merchant/tables', headers=manager_headers,
                                                  data={'name': f'测试{seats}座', 'seats': seats}).json()
                    assert result['code'] == 0, result
                page.locator('[data-view=tables]').click()
                for seats in (2, 4, 8, 12):
                    seat_card = page.locator('.table-card').filter(has_text=f'测试{seats}座')
                    seat_card.wait_for()
                    assert seat_card.locator('.table-chair').count() == min(seats, 10)
                    assert ('座位示意' in seat_card.inner_text()) == (seats > 10)
                table_list = lambda: context.request.get(base + '/api/v1/merchant/tables', headers=manager_headers).json()['data']['list']
                table_data = next(t for t in table_list() if t['id'] == table_id)
                session = context.request.post(base + '/api/v1/sessions', data={'tableCode': table_data['tableCode']}).json()['data']
                customer_headers = {'Authorization': 'Bearer ' + session['tableToken']}
                menu = context.request.get(base + '/api/v1/menu').json()['data']
                dish = next(d for category in menu['categories'] for d in category['dishes'] if d['status'] == 'on')
                # 烧烤演示集（ADR-0004 D8）：全部菜品带必选辣度规格，下单需带任一在售 skuId
                dish_sku = (dish.get('skus') or [{}])[0].get('skuId', '')
                def order(diners, dining_type='dine_in'):
                    result = context.request.post(base + '/api/v1/orders', headers=customer_headers,
                                                  data={'items': [{'dishId': dish['id'], 'skuId': dish_sku, 'quantity': 1, 'confirmedPrice': (dish.get('skus') or [{'price': dish['price']}])[0]['price']}],
                                                        'diners': diners, 'diningType': dining_type}).json()
                    assert result['code'] == 0, result
                order(3)
                page.wait_for_function("Array.from(document.querySelectorAll('.table-card')).some(x => x.innerText.includes('验收桌') && x.innerText.includes('3 人'))", timeout=15000)
                assert next(t for t in table_list() if t['id'] == table_id)['currentDiners'] == 3
                page.set_viewport_size({'width': 375, 'height': 812})
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                assert card.locator('.table-chair.occupied').count() == 3
                assert card.locator('.acts button').count() == 5
                # 就餐中且有活跃会话：结算按钮可点且仍是首位（F-M014）
                assert not card.locator('.acts button[data-settle]').is_disabled()
                assert card.locator('.acts button').first.get_attribute('data-settle') == table_id
                assert card.locator('.acts').evaluate('(el) => Array.from(el.children).every(b => b.offsetTop === el.children[0].offsetTop && b.getBoundingClientRect().right <= el.getBoundingClientRect().right + 1)')
                page.set_viewport_size({'width': 1280, 'height': 720})
                order(5)
                assert next(t for t in table_list() if t['id'] == table_id)['currentDiners'] == 5
                order(2, 'takeaway')
                assert next(t for t in table_list() if t['id'] == table_id)['currentDiners'] == 5
                context.request.post(base + '/api/v1/merchant/tables/' + table_id + '/release', headers=manager_headers)
                page.wait_for_function("Array.from(document.querySelectorAll('.table-card')).some(x => x.innerText.includes('验收桌') && x.innerText.includes('暂无人数'))", timeout=15000)
                assert next(t for t in table_list() if t['id'] == table_id)['currentDiners'] is None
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
                def fail_png(route):
                    route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"服务不可用"}')
                context.route('**/qrcode.png?*', fail_png)
                card.locator('[data-qr]').click(); page.locator('#regenerateQr').wait_for()
                page.get_by_text('二维码下载暂不可用').wait_for()
                assert page.locator('#savePng').get_attribute('href') is None
                page.locator('.sheet.show [data-sheet-close]').click()
                page.locator('.sheet').wait_for(state='detached')
                context.unroute('**/qrcode.png?*', fail_png)
                card.locator('[data-qr]').click(); page.locator('.sheet.show #regenerateQr').wait_for()
                page.get_by_role('alert').get_by_text('当前二维码指向本机地址', exact=False).wait_for()
                qr_endpoint = base + '/api/v1/merchant/tables/' + table_id + '/qrcode'
                old_qr = context.request.get(qr_endpoint, headers=manager_headers).json()['data']
                old_code = old_qr['tableCode']
                assert old_qr['baseUsed'] == base and old_qr['url'] == base + '/t/' + old_code
                assert page.locator('#qrBox svg').count() == 1
                assert page.locator('#qrUrl, #qrBase, #qrBasePick, #applyBase').count() == 0
                for width, height in ((320, 568), (375, 812), (1280, 720)):
                    page.set_viewport_size({'width': width, 'height': height})
                    download = page.locator('#savePng')
                    download.scroll_into_view_if_needed()
                    assert download.evaluate('''el => {
                        const box = el.getBoundingClientRect();
                        const range = document.createRange(); range.selectNodeContents(el);
                        const text = range.getBoundingClientRect();
                        return box.height >= 44 && box.left >= 0 && box.right <= innerWidth &&
                          Math.abs((box.top + box.bottom) / 2 - (text.top + text.bottom) / 2) < 2 &&
                          text.left >= box.left && text.right <= box.right;
                    }''')
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.evaluate("window.open = function (url) { window.openedQrUrl = url; }")
                page.locator('#openUrl').click()
                assert page.evaluate('window.openedQrUrl') == old_qr['url']
                page.wait_for_function("document.querySelector('#savePng').href.startsWith('blob:')")
                page.locator('#regenerateQr').click(); page.get_by_text('桌台码已更换，请保存并重新打印').wait_for()
                new_qr = context.request.get(qr_endpoint, headers=manager_headers).json()['data']
                new_code = new_qr['tableCode']
                assert old_code != new_code
                page.locator('#openUrl').click()
                assert page.evaluate('window.openedQrUrl') == new_qr['url']
                page.wait_for_function("document.querySelector('#savePng').href.startsWith('blob:')")
                assert page.locator('#savePng').get_attribute('download') == 'table-' + new_code + '.png'
                actual_png = page.evaluate("async () => Array.from(new Uint8Array(await (await fetch(document.querySelector('#savePng').href)).arrayBuffer()))")
                expected_png = context.request.get(qr_endpoint + '.png?scale=12', headers=manager_headers).body()
                assert bytes(actual_png) == expected_png
                assert context.request.get(base + '/api/v1/tables/' + old_code).json()['code'] != 0
                assert context.request.get(base + '/api/v1/tables/' + new_code).json()['code'] == 0
                assert any('旧二维码立即失效' in text for text in confirmations)
                # ---- 删除桌台：物理删除（含带订单桌台），历史订单保留桌名快照 ----
                page.locator('.sheet.show [data-sheet-close]').click()
                page.locator('.sheet').wait_for(state='detached')
                card.locator('[data-del-table]').click()
                page.get_by_text('桌台已删除').wait_for()
                card.wait_for(state='detached')
                assert all(t['id'] != table_id for t in table_list())
                assert context.request.get(base + '/api/v1/tables/' + new_code).json()['code'] != 0
                history_orders = context.request.get(base + '/api/v1/merchant/orders', headers=manager_headers).json()['data']['list']
                assert any(o.get('tableId') == table_id and (o.get('table') or {}).get('name') == '验收桌' for o in history_orders)
                deleted_a = context.request.post(base + '/api/v1/merchant/tables', headers=manager_headers,
                                                 data={'name': '删除桌A', 'seats': 4}).json()['data']
                page.locator('[data-view=tables]').click()
                card_a = page.locator('.table-card').filter(has_text='删除桌A')
                card_a.wait_for()
                card_a.locator('[data-del-table]').click()
                page.get_by_text('桌台已删除').wait_for()
                card_a.wait_for(state='detached')
                assert all(t['id'] != deleted_a['id'] for t in table_list())
                assert context.request.get(base + '/api/v1/tables/' + deleted_a['tableCode']).json()['code'] != 0
                context.request.post(base + '/api/v1/merchant/tables', headers=manager_headers,
                                     data={'name': '删除桌B', 'seats': 2})
                page.locator('[data-view=tables]').click()
                card_b = page.locator('.table-card').filter(has_text='删除桌B')
                card_b.wait_for()
                card_b.locator('[data-edit-table]').click()
                page.locator('.sheet.show #deleteTable').click()
                page.get_by_text('桌台已删除').wait_for()
                card_b.wait_for(state='detached')
                assert all(t['name'] != '删除桌B' for t in table_list())
                assert not errors, errors
                browser.close(); print('PASS: table validation, edit, release and QR rotation')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

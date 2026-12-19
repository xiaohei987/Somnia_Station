"""New-order toast, tab badge and do-not-disturb behaviour for the manager account."""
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
# 对应测试文档 001：N-1（第 330 行）、N-3（第 332 行）。Web 层验 toast、角标、顶栏
# 「待接单」与 30 秒时延；两声提示音与震动实感属 App 层（§5.0），勿扰下静音路径
# 的计数为 0。非勿扰时提示音/震动的触发已由 test_merchant_notifications_browser.py 覆盖。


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
                browser = p.chromium.launch(headless=True)
                try:
                    context = browser.new_context(service_workers='block')
                    context.add_init_script('''
                      window.__sounds = 0; window.__vibrations = 0;
                      window.AudioContext = function () { window.__sounds++; return {
                        currentTime: 0, destination: {},
                        createOscillator: () => ({frequency: {}, connect() {}, start() {}, stop() {}}),
                        createGain: () => ({gain: {setValueAtTime() {}, exponentialRampToValueAtTime() {}}, connect() {}})
                      }; };
                      Object.defineProperty(navigator, 'vibrate', {value: () => { window.__vibrations++; return true; }});
                    ''')
                    page = context.new_page(); errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(base + '/m/')
                    page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                    page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                    page.locator('[data-view=dishes]').click(); page.locator('#addDishBtn').wait_for()

                    def wait_alert_toast(text, timeout=30000):
                        # toast 隐藏后 textContent 仍保留，必须连 .show 一起断言才是「正在显示」
                        page.wait_for_function("t => { const el = document.getElementById('toast'); return el.classList.contains('show') && el.textContent === t; }", arg=text, timeout=timeout)

                    def place_order(client_no):
                        session = context.request.post(base + '/api/v1/sessions', data={'tableCode': 't-a1b2c3'}).json()['data']
                        headers = {'Authorization': 'Bearer ' + session['tableToken']}
                        menu = context.request.get(base + '/api/v1/menu').json()['data']['categories']
                        dish = next(d for c in menu for d in c['dishes'] if d['name'] == '香菜牛肉')
                        sku = dish['skus'][0]
                        result = context.request.post(base + '/api/v1/orders', headers=headers, data={
                            'items': [{'dishId': dish['id'], 'skuId': sku['skuId'], 'quantity': 1, 'confirmedPrice': sku['price']}],
                            'diners': 2, 'clientOrderNo': client_no}).json()
                        assert result['code'] == 0, result

                    # N-1 前置：在「菜品」页停留 10 秒以上，首轮游标与快照对账完成后不再补报
                    page.wait_for_timeout(10500)
                    assert page.locator('#pendingPill').inner_text() == '待接单 0'
                    badge = page.locator('[data-order-badge]')
                    assert badge.is_hidden()
                    start = time.monotonic()
                    place_order('badge-n1')
                    wait_alert_toast('有 1 个新订单，请及时接单')
                    elapsed = time.monotonic() - start
                    assert elapsed < 30, '新单提醒超过 30 秒: %.1fs' % elapsed
                    page.wait_for_function("() => document.getElementById('pendingPill').textContent === '待接单 1'", timeout=10000)
                    page.wait_for_function("() => { const el = document.querySelector('[data-order-badge]'); return !el.hidden && el.textContent === '1'; }", timeout=10000)

                    # —— N-3 勿扰：按钮文案切换；开启后无声音/震动，toast 与角标照常 ——
                    page.locator('[data-view=settings]').click()
                    toggle = page.locator('#muteAlerts')
                    assert toggle.inner_text() == '勿扰：已关闭'
                    toggle.click()
                    assert toggle.inner_text() == '勿扰：已开启'
                    sounds_before = page.evaluate('window.__sounds')
                    vibrations_before = page.evaluate('window.__vibrations')
                    start = time.monotonic()
                    place_order('badge-n3-muted')
                    wait_alert_toast('有 1 个新订单，请及时接单')
                    assert time.monotonic() - start < 30
                    page.wait_for_function("() => document.getElementById('pendingPill').textContent === '待接单 2'", timeout=10000)
                    page.wait_for_function("() => { const el = document.querySelector('[data-order-badge]'); return !el.hidden && el.textContent === '2'; }", timeout=10000)
                    assert page.evaluate('window.__sounds') == sounds_before
                    assert page.evaluate('window.__vibrations') == vibrations_before
                    # 测完关掉勿扰
                    toggle.click()
                    assert toggle.inner_text() == '勿扰：已关闭'
                    assert not errors, errors
                    browser.close(); print('PASS: N-1 toast/badge/pill within 30s, N-3 do-not-disturb keeps toast and badge mute')
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

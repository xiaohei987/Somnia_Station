"""Service calls: live backend, two independent merchant sessions, and recovery."""
import json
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
                contexts = [browser.new_context(service_workers='block') for _ in range(2)]
                for ctx in contexts:
                    ctx.add_init_script("""window.__beepCount = 0;
                      const NativeAudioContext = window.AudioContext || window.webkitAudioContext;
                      window.AudioContext = function () { window.__beepCount++; return new NativeAudioContext(); };
                    """)
                pages = [ctx.new_page() for ctx in contexts]; errors = []
                # 统一商家账号后，店员已停用；用同一商家账号的两个独立会话验证跨设备同步。
                for page, user in zip(pages, ('manager', 'manager')):
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(base + '/m/'); page.locator('#username').fill(user); page.locator('#password').fill(user + '123')
                    page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                    page.locator('[data-view=calls]').click(); page.get_by_text('暂无未处理呼叫').wait_for()
                session = contexts[0].request.post(base + '/api/v1/sessions', data={'tableCode': 't-a1b2c3'}).json()['data']
                headers = {'Authorization': 'Bearer ' + session['tableToken']}
                result = contexts[0].request.post(base + '/api/v1/service-calls', headers=headers, data={'kind': 'service'}).json()
                assert result['code'] == 0
                pages[0].get_by_text('有 1 个新服务呼叫，请及时处理').wait_for(timeout=12000)
                assert pages[0].evaluate('window.__beepCount') >= 1
                for page in pages:
                    page.get_by_text('呼叫服务', exact=True).wait_for(timeout=12000)
                    assert page.locator('[data-call-badge]').inner_text() == '1'
                pages[0].locator('[data-resolve-call]').click(); pages[0].get_by_text('呼叫已处理').wait_for()
                pages[1].get_by_text('暂无未处理呼叫').wait_for(timeout=12000)
                pages[1].locator('[data-call-tab=resolved]').click(); pages[1].get_by_text('呼叫服务', exact=True).wait_for()
                pages[1].get_by_text('已处理', exact=True).first.wait_for()
                # Failed writes must keep the call pending and must not claim success.
                assert contexts[0].request.post(base + '/api/v1/service-calls', headers=headers, data={'kind': 'water'}).json()['code'] == 0
                pages[1].locator('[data-call-tab=pending]').click(); pages[1].get_by_text('请求加水').wait_for()
                def fail(route):
                    route.fulfill(status=503, content_type='application/json', body=json.dumps({'code': 5000, 'message': '处理失败'}))
                contexts[1].route('**/merchant/service-calls/*/resolve', fail)
                pages[1].locator('[data-resolve-call]').click(); pages[1].get_by_text('处理失败').wait_for()
                pages[1].get_by_text('请求加水').wait_for(); assert pages[1].locator('[data-resolve-call]').count() == 1
                assert not errors, errors
                browser.close(); print('PASS: two-device service calls, notifications, resolution and error recovery')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

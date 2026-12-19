"""Run on a disposable Android emulator with the isolated test package installed."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

import test_tester_cache_upgrade as cache_test

ROOT = Path(__file__).resolve().parents[1]
ADB = os.environ.get('SOMNIA_ANDROID_ADB', '')
SERIAL = os.environ.get('SOMNIA_ANDROID_SERIAL', '')
PACKAGE = 'com.somnia.station.test'


def main():
    if not ADB or not SERIAL.startswith('emulator-'):
        raise RuntimeError('Specify an isolated emulator and Android adb')
    username = os.environ.get('SOMNIA_TEST_IDENTITY', 'test')
    if username not in ('test', 'manager'):
        raise RuntimeError('Unsupported test identity')
    versions = cache_test.service_worker_versions()
    password = 'test123?' if username == 'test' else 'manager123'
    with tempfile.TemporaryDirectory() as directory:
        backend_port, proxy_port = cache_test.free_port(), cache_test.free_port()
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = directory
        backend = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(backend_port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        old = {'enabled': True, 'versions': versions}
        proxy = cache_test.start_proxy(backend_port, proxy_port, old)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(f'http://127.0.0.1:{backend_port}/api/v1/health', timeout=.2).close()
                    break
                except Exception:
                    if backend.poll() is not None:
                        raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else:
                raise RuntimeError('backend did not start')
            def adb(*args):
                subprocess.run([ADB, '-s', SERIAL, *args], check=True, stdout=subprocess.DEVNULL)
            adb('reverse', f'tcp:{proxy_port}', f'tcp:{proxy_port}')
            adb('shell', 'pm', 'clear', PACKAGE)
            base = f'http://127.0.0.1:{proxy_port}'
            adb('shell', 'am', 'start', '-n', PACKAGE + '/com.somnia.station.MainActivity', '--es', 'base', base)
            os.environ['SOMNIA_ANDROID_BASE'] = base
            os.environ['SOMNIA_ANDROID_PACKAGE'] = PACKAGE
            import test_merchant_android_webview as helper
            with helper.connect_page() as ws:
                helper.wait_for(ws, "!!document.querySelector('#doLogin')")
                helper.evaluate(ws, "document.querySelector('#username').value='" + username + "'; document.querySelector('#password').value='" + password + "'; document.querySelector('#doLogin').click()")
                helper.wait_for(ws, "!!document.querySelector('#logoutBtn')")
                assert helper.evaluate(ws, "!!document.querySelector('[data-view=test]')") == (username == 'test')
                # Android 直接重载服务器提供的版本化 H5，Service Worker 升级由 PWA 测试覆盖。
                assert helper.evaluate(ws, "navigator.userAgent.includes('SomniaStationApp/') && !navigator.serviceWorker?.controller")
                assert helper.evaluate(ws, "document.querySelector('script[src*=\"merchant/app.js\"]').src.includes('" + versions['old_asset'] + "')")
                session = helper.evaluate(ws, "localStorage.getItem('somnia:merchant:session')")
                old['enabled'] = False
                helper.evaluate(ws, 'location.reload()')
                helper.wait_for(ws, "document.querySelector('script[src*=' + JSON.stringify('merchant/app.js') + ']')?.src.includes('" + versions['asset'] + "')")
                helper.wait_for(ws, "!!document.querySelector('#logoutBtn')")
                assert helper.evaluate(ws, "!!document.querySelector('[data-view=test]')") == (username == 'test')
                assert helper.evaluate(ws, "document.querySelector('script[src*=\"merchant/app.js\"]').src.includes('" + versions['asset'] + "')")
                assert helper.evaluate(ws, "localStorage.getItem('somnia:merchant:session')") == session
            print('PASS: Android WebView asset upgrade preserves ' + username + ' session')
        finally:
            subprocess.run([ADB, '-s', SERIAL, 'reverse', '--remove', f'tcp:{proxy_port}'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            proxy.shutdown()
            proxy.server_close()
            backend.terminate()
            backend.wait(timeout=10)


if __name__ == '__main__':
    main()

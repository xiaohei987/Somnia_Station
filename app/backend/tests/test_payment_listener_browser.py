"""HTTPS manager workflow for listener pairing; uses only temporary data."""
import datetime
import ipaddress
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from playwright.sync_api import sync_playwright


def test_browser_cannot_enable_local_listener_and_settings_hide_pairing(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), False)
            .sign(key, hashes.SHA256()))
    cert_file, key_file = tmp_path / 'cert.pem', tmp_path / 'key.pem'
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = str(tmp_path / 'data')
    process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'somnia.main:app', '--host', '127.0.0.1', '--port', str(port),
                                '--ssl-certfile', str(cert_file), '--ssl-keyfile', str(key_file)],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=.2): break
            except OSError:
                if process.poll() is not None: raise RuntimeError('backend stopped')
                time.sleep(.1)
        else: raise RuntimeError('backend startup timed out')
        with sync_playwright() as p:
            edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
            path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
            browser = p.chromium.launch(headless=True, **({'executable_path': path} if path else {}))
            context = browser.new_context(ignore_https_errors=True, service_workers='block', viewport={'width': 390, 'height': 844})
            page = context.new_page(); errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('https://127.0.0.1:%d/m/' % port)
            page.locator('#username').fill('manager'); page.locator('#password').fill('manager123'); page.locator('#doLogin').click()
            page.locator('#logoutBtn').wait_for()
            page.locator('[data-view=calls]').click()
            switch = page.locator('#vmqIndicator')
            switch.get_by_text('监听未开启').wait_for()
            assert switch.get_attribute('role') == 'switch'
            assert switch.get_attribute('aria-checked') == 'false'
            assert switch.is_disabled()
            assert 'Android 商家 App' in page.locator('#listenerHint').inner_text()
            page.locator('[data-view=settings]').click()
            page.locator('#listenerStatus').get_by_text('监听未开启').wait_for()
            assert page.locator('#listenerPair').count() == 0
            assert page.locator('#listenerEvents').count() == 1
            page.locator('[data-view=calls]').click()
            page.locator('#logoutBtn').click()
            page.locator('#username').fill('test'); page.locator('#password').fill('test123?'); page.locator('#doLogin').click()
            page.locator('#logoutBtn').wait_for()
            page.locator('[data-view=calls]').click()
            assert page.locator('#vmqIndicator').is_disabled()
            assert '测试环境' in page.locator('#listenerHint').inner_text()
            assert not errors, errors
            # Model the native callback separately from the server's door-wide state:
            # another phone's online device must never make this phone look online.
            app_context = browser.new_context(ignore_https_errors=True, service_workers='block',
                user_agent='Mozilla/5.0 SomniaStationApp/1.0', viewport={'width': 390, 'height': 844})
            app_page = app_context.new_page()
            remote = {'state': 'online', 'deviceId': 'a' * 32}
            def status_route(route):
                if remote.get('failure'):
                    route.abort()
                else:
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'data': remote}))
            app_page.route('**/api/v1/merchant/payment-listener/status', status_route)
            app_page.goto('https://127.0.0.1:%d/m/' % port)
            app_page.locator('#username').fill('manager'); app_page.locator('#password').fill('manager123'); app_page.locator('#doLogin').click()
            app_page.locator('#logoutBtn').wait_for()
            app_page.locator('[data-view=calls]').click()
            local = {'enabled': True, 'deviceId': 'b' * 32, 'permission': True, 'connected': True, 'review': False}
            app_page.wait_for_timeout(500)
            app_page.evaluate('(value) => window.somniaListenerNative(value)', local)
            # 开关位置跟随本机启用状态；服务端在线但本机授权失配时不得显示「监听已开启」
            switch = app_page.locator('#vmqIndicator')
            switch.get_by_text('本机已开启 · 服务不可用').wait_for()
            assert switch.get_attribute('aria-checked') == 'true'
            assert app_page.locator('#listenerHint').inner_text() == '本机授权已失效，请关闭后重新开启。'
            local['deviceId'] = 'a' * 32
            app_page.evaluate('(value) => window.somniaListenerNative(value)', local)
            switch.get_by_text('监听已开启').wait_for()
            assert switch.get_attribute('aria-checked') == 'true'
            for key, value in [('permission', False), ('connected', False), ('enabled', False)]:
                changed = dict(local); changed[key] = value
                app_page.evaluate('(value) => window.somniaListenerNative(value)', changed)
                switch.get_by_text('监听未开启').wait_for()
                assert switch.get_attribute('aria-checked') == 'false'
            # review：上传暂停但本机开关仍在开启位，提示分别可见
            review_local = dict(local); review_local['enabled'] = True; review_local['review'] = True
            app_page.evaluate('(value) => window.somniaListenerNative(value)', review_local)
            switch.get_by_text('本机已开启 · 服务不可用').wait_for()
            assert switch.get_attribute('aria-checked') == 'true'
            assert '本机上传已暂停' in app_page.locator('#listenerHint').inner_text()
            review_local['enabled'] = False
            app_page.evaluate('(value) => window.somniaListenerNative(value)', review_local)
            switch.get_by_text('监听未开启').wait_for()
            assert switch.get_attribute('aria-checked') == 'false'
            assert '本机上传已暂停' in app_page.locator('#listenerHint').inner_text()
            for server_state in ('offline', 'vmq_unavailable', 'review'):
                remote['state'] = server_state
                app_page.locator('#refreshCalls').click()
                app_page.wait_for_timeout(500)
                app_page.evaluate('(value) => window.somniaListenerNative(value)', local)
                # 本机已开启但服务端异常：开关在开启位，且不得显示「监听已开启」（F-M012）
                switch.get_by_text('本机已开启 · 服务不可用').wait_for()
                assert switch.get_attribute('aria-checked') == 'true'
                assert switch.get_by_text('监听已开启').count() == 0
            remote['failure'] = True
            app_page.locator('#refreshCalls').click()
            app_page.wait_for_timeout(500)
            assert switch.get_attribute('aria-checked') == 'false'
            assert '后端不可达' in app_page.locator('#listenerHint').inner_text()
            app_context.close()
            browser.close()
    finally:
        process.terminate()
        try: process.wait(timeout=5)
        except subprocess.TimeoutExpired: process.kill(); process.wait()

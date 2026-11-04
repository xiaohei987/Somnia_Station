"""Exercise the merchant H5 inside a debuggable, isolated Android WebView.

Requires an emulator and an APK built from the current sources with WebView debugging
and a separate test application ID. SOMNIA_ANDROID_* values must target that APK.
"""
import json, os, subprocess, time, urllib.request
from websockets.sync.client import connect

ADB = os.environ.get('SOMNIA_ANDROID_ADB', '')
SERIAL = os.environ.get('SOMNIA_ANDROID_SERIAL', 'emulator-5556')
PACKAGE = os.environ.get('SOMNIA_ANDROID_PACKAGE', 'com.somnia.station.test')
BASE = os.environ.get('SOMNIA_ANDROID_BASE', 'http://10.0.2.2:18765')
PORT = '19222'

def adb(*args):
    return subprocess.check_output([ADB, '-s', SERIAL, *args], text=True).strip()

def connect_page():
    for _ in range(100):
        try:
            pid = adb('shell', 'pidof', PACKAGE).split()[0]
            adb('forward', 'tcp:' + PORT, 'localabstract:webview_devtools_remote_' + pid)
            pages = json.load(urllib.request.urlopen('http://127.0.0.1:' + PORT + '/json', timeout=2))
            page = next(page for page in pages if page['url'].startswith(BASE + '/m/'))
            return connect(page['webSocketDebuggerUrl'])
        except Exception:
            time.sleep(.2)
    raise RuntimeError('WebView not available')

def evaluate(ws, expression):
    ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {'expression': expression, 'returnByValue': True}}))
    while True:
        result = json.loads(ws.recv(timeout=10))
        if result.get('id') == 1:
            if 'exceptionDetails' in result.get('result', {}): raise RuntimeError('JavaScript evaluation failed')
            return result['result']['result'].get('value')

def command(ws, method, params):
    ws.send(json.dumps({'id': 2, 'method': method, 'params': params}))
    while True:
        response = json.loads(ws.recv(timeout=10))
        if response.get('id') == 2:
            if 'error' in response: raise RuntimeError(response['error']['message'])
            return

def wait_for(ws, expression):
    for _ in range(100):
        if evaluate(ws, expression): return
        time.sleep(.2)
    raise AssertionError('WebView state timed out: ' + expression)

def main():
    if not ADB:
        raise RuntimeError('Set SOMNIA_ANDROID_ADB to the Android SDK adb executable')
    # Start from a clean profile so the workbench always opens on the login page.
    adb('shell', 'pm', 'clear', PACKAGE)
    # The test APK keeps the original java package, so the activity is the FQCN.
    adb('shell', 'am', 'start', '-n', PACKAGE + '/com.somnia.station.MainActivity', '--es', 'base', BASE)
    with connect_page() as ws:
        wait_for(ws, "!!document.querySelector('#doLogin')")
        evaluate(ws, "document.querySelector('#username').value='manager'; document.querySelector('#password').value='manager123'; document.querySelector('#doLogin').click()")
        wait_for(ws, "!!document.querySelector('#logoutBtn')")
        previous = evaluate(ws, "JSON.parse(localStorage.getItem('somnia:merchant:session')).refreshToken")
        evaluate(ws, "let s=JSON.parse(localStorage.getItem('somnia:merchant:session')); s.refreshAt=1; localStorage.setItem('somnia:merchant:session',JSON.stringify(s))")
        # Chromium batches DOM-storage writes; let it commit before a forced process kill.
        time.sleep(5)

    adb('shell', 'am', 'force-stop', PACKAGE)
    adb('shell', 'am', 'start', '-n', PACKAGE + '/com.somnia.station.MainActivity', '--es', 'base', BASE)
    with connect_page() as ws:
        wait_for(ws, "!!document.querySelector('#logoutBtn')")
        current = evaluate(ws, "JSON.parse(localStorage.getItem('somnia:merchant:session')).refreshToken")
        assert current and current != previous, 'restart must restore and renew the session'
        # Pause a successful refresh after the server has rotated the credential,
        # then kill the process before WebView receives the response.
        command(ws, 'Fetch.enable', {'patterns': [{'urlPattern': '*/auth/merchant/refresh', 'requestStage': 'Response'}]})
        evaluate(ws, "let s=JSON.parse(localStorage.getItem('somnia:merchant:session')); s.refreshAt=1; localStorage.setItem('somnia:merchant:session',JSON.stringify(s)); location.reload()")
        while True:
            event = json.loads(ws.recv(timeout=20))
            if event.get('method') == 'Fetch.requestPaused':
                assert event['params'].get('responseStatusCode') == 200
                break
    adb('shell', 'am', 'force-stop', PACKAGE)
    adb('shell', 'am', 'start', '-n', PACKAGE + '/com.somnia.station.MainActivity', '--es', 'base', BASE)
    with connect_page() as ws:
        wait_for(ws, "!!document.querySelector('#logoutBtn')")
        assert evaluate(ws, "JSON.parse(localStorage.getItem('somnia:merchant:session')).refreshToken") != current
        evaluate(ws, "document.querySelector('#logoutBtn').click()")
        wait_for(ws, "!!document.querySelector('#doLogin')")
        assert evaluate(ws, "localStorage.getItem('somnia:merchant:session') === null")
        wait_for(ws, "document.body.innerText.includes('当前设备会话已撤销')")
        evaluate(ws, "document.querySelector('#username').value='manager'; document.querySelector('#password').value='manager123'; document.querySelector('#doLogin').click()")
        wait_for(ws, "!!document.querySelector('#logoutBtn')")
        command(ws, 'Network.enable', {})
        command(ws, 'Network.emulateNetworkConditions', {'offline': True, 'latency': 0, 'downloadThroughput': 0, 'uploadThroughput': 0})
        evaluate(ws, "document.querySelector('#logoutBtn').click()")
        wait_for(ws, "!!document.querySelector('#doLogin')")
        assert evaluate(ws, "localStorage.getItem('somnia:merchant:session') === null")
        wait_for(ws, "document.body.innerText.includes('无法确认服务端会话是否撤销')")
        command(ws, 'Network.emulateNetworkConditions', {'offline': False, 'latency': 0, 'downloadThroughput': -1, 'uploadThroughput': -1})
    print('PASS: Android WebView login, restart, renewal, online and offline logout')


if __name__ == '__main__':
    main()

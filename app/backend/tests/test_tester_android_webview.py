"""Manual-run test: isolated debuggable test package and disposable backend only.

Set SOMNIA_ANDROID_ADB, SOMNIA_ANDROID_SERIAL, SOMNIA_ANDROID_BASE and
SOMNIA_ANDROID_PACKAGE to an already started test package. Never clears data.
"""
import importlib.util
import os
from pathlib import Path

spec = importlib.util.spec_from_file_location('android_webview', Path(__file__).with_name('test_merchant_android_webview.py'))
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def main():
    if not helper.ADB or helper.PACKAGE != 'com.somnia.station.test':
        raise RuntimeError('Specify adb and the isolated com.somnia.station.test package')
    with helper.connect_page() as ws:
        helper.wait_for(ws, "!!document.querySelector('#doLogin')")
        helper.evaluate(ws, "document.querySelector('#username').value='test'; document.querySelector('#password').value='test123?'; document.querySelector('#doLogin').click()")
        helper.wait_for(ws, "!!document.querySelector('[data-view=test]')")
        helper.evaluate(ws, "document.querySelector('[data-view=calls]').click()")
        helper.wait_for(ws, "document.querySelector('#listenerHint')?.textContent.includes('测试环境不支持真实收款监听') && document.querySelector('#vmqIndicator')?.getAttribute('aria-disabled') === 'true'")
        helper.evaluate(ws, "document.querySelector('[data-view=settings]').click()")
        helper.wait_for(ws, "document.querySelector('#savePayment')?.disabled && document.querySelector('#listenerReview')?.disabled")
        helper.evaluate(ws, "document.querySelector('[data-view=test]').click()")
        helper.evaluate(ws, "document.querySelector('[data-test-action=orders]').click()")
        helper.wait_for(ws, "document.querySelector('#testResult')?.textContent.includes('已生成待接单')")
        assert helper.evaluate(ws, 'document.documentElement.scrollWidth <= innerWidth')
        helper.wait_for(ws, "!!navigator.serviceWorker.controller")
        helper.command(ws, 'Network.enable', {})
        helper.command(ws, 'Network.emulateNetworkConditions', {'offline': True, 'latency': 0, 'downloadThroughput': 0, 'uploadThroughput': 0})
        helper.evaluate(ws, 'location.reload()')
        helper.wait_for(ws, "!!document.querySelector('#retryBoot')")
        assert helper.evaluate(ws, "!!localStorage.getItem('somnia:merchant:session')")
        helper.command(ws, 'Network.emulateNetworkConditions', {'offline': False, 'latency': 0, 'downloadThroughput': -1, 'uploadThroughput': -1})
        helper.evaluate(ws, "document.querySelector('#retryBoot').click()")
        helper.wait_for(ws, "!!document.querySelector('[data-view=test]')")
        helper.evaluate(ws, 'location.reload()')
        helper.wait_for(ws, "!!document.querySelector('[data-view=test]')")
        helper.evaluate(ws, "document.querySelector('#logoutBtn').click()")
        helper.wait_for(ws, "!!document.querySelector('#doLogin')")
        helper.evaluate(ws, "document.querySelector('#username').value='manager'; document.querySelector('#password').value='manager123'; document.querySelector('#doLogin').click()")
        helper.wait_for(ws, "document.body.innerText.includes('演示商家') && !!document.querySelector('#logoutBtn')")
        assert helper.evaluate(ws, "!document.querySelector('[data-view=test]')")
        helper.evaluate(ws, "document.querySelector('[data-view=settings]').click()")
        helper.wait_for(ws, "document.querySelector('#savePayment') && !document.querySelector('#savePayment').disabled")
    print('PASS: Android WebView test account, payment restrictions and test orders')


if __name__ == '__main__':
    main()

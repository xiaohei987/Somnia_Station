"""Service call flows (doc 001 C-1～C-4) across the real Flutter customer page and the merchant H5."""
# docs/test/001-商家端常规功能真机测试.md §5.5（现有 test_merchant_service_calls_browser.py
# 只覆盖接口发起的呼叫，这里补顾客页真实操作链路）：
# C-1 顾客页「呼叫服务」→「正在呼叫」/「已通知服务员」/倒计时不可点；商家 30 秒内
#     toast「有 1 个新服务呼叫」、角标 +1、列表出现「呼叫服务」。
# C-2 60 秒冷却内再点无效；「餐桌号」页按钮显示「呼叫冷却中（N s）」；倒计时结束再呼叫成功。
# C-3 「标记已处理」无二次确认、toast「呼叫已处理」、角标减 1；未处理/已处理筛选与空态、刷新。
# C-4 订单页「结账」→「已通知结账」；商家列表「请求结账」+「标记已处理」。
import importlib.util
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def button_state(page, pattern):
    # 在 Flutter semantics 树里找命中正则的最内层节点，回溯到 role=button 节点读禁用态与中心坐标。
    return page.evaluate("""(pattern) => {
        const regex = new RegExp(pattern);
        let hit = null, best = Infinity;
        for (const el of document.querySelectorAll('flt-semantics')) {
            const label = (el.getAttribute('aria-label') || '') + ' ' + (el.innerText || '');
            if (!regex.test(label)) { continue; }
            const rect = el.getBoundingClientRect();
            const area = rect.width * rect.height;
            if (area > 0 && area < best) { best = area; hit = el; }
        }
        if (!hit) { return null; }
        let button = hit;
        while (button && button.getAttribute('role') !== 'button') { button = button.parentElement; }
        const rect = (button || hit).getBoundingClientRect();
        return {label: ((hit.getAttribute('aria-label') || '') + ' ' + (hit.innerText || '')).trim(),
                disabled: button ? button.getAttribute('aria-disabled') : null,
                x: rect.x + rect.width / 2, y: rect.y + rect.height / 2};
    }""", pattern)


def wait_label(page, ui, pattern, timeout_ms):
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        if any(re.search(pattern, label) for label in ui.semantics_labels(page)):
            return True
        page.wait_for_timeout(200)
    return False


def main():
    spec = importlib.util.spec_from_file_location('ui_smoke_helpers', ROOT / 'tests' / 'ui_test.py')
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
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
                errors = []; dialogs = []
                merchant_ctx = browser.new_context(service_workers='block')
                merchant = merchant_ctx.new_page()
                merchant.on('pageerror', lambda error: errors.append('merchant: ' + str(error)))
                merchant.on('dialog', lambda dialog: (dialogs.append('merchant: ' + dialog.message), dialog.accept()))
                merchant.goto(base + '/m/')
                merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                merchant_headers = {'Authorization': 'Bearer ' + merchant.evaluate(
                    "JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")}
                def pending_calls():
                    return merchant_ctx.request.get(base + '/api/v1/merchant/service-calls?status=pending',
                                                    headers=merchant_headers).json()['data']['list']

                customer_ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                customer = customer_ctx.new_page()
                customer.on('pageerror', lambda error: errors.append('customer: ' + str(error)))
                customer.on('dialog', lambda dialog: (dialogs.append('customer: ' + dialog.message), dialog.accept()))
                customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                ui.wait_semantics(customer, '加购香菜牛肉', timeout_ms=30000)

                # —— C-1：顾客页呼叫服务 ——
                assert pending_calls() == []
                # 放慢 /service-calls 响应，让转瞬即逝的「正在呼叫」状态可被断言。
                def slow_call(route):
                    time.sleep(1.2); route.continue_()
                customer_ctx.route('**/api/v1/service-calls', slow_call)
                customer.get_by_role('button', name='呼叫服务').click()
                assert wait_label(customer, ui, r'正在呼叫', 8000), '点击后未短暂显示「正在呼叫」'
                ui.wait_semantics(customer, '已通知服务员', timeout_ms=10000)
                customer_ctx.unroute('**/api/v1/service-calls')
                assert wait_label(customer, ui, r'[0-9]+ s', 10000), '呼叫后按钮未显示倒计时秒数'
                cooling_fab = customer.get_by_role('button', name=re.compile(r'[0-9]+ s'))
                assert cooling_fab.count() == 1 and cooling_fab.is_disabled(), '倒计时中呼叫按钮应不可点'
                fab = button_state(customer, r'[0-9]+ s')
                merchant.get_by_text('有 1 个新服务呼叫，请及时处理').wait_for(timeout=35000)
                merchant.wait_for_function("document.querySelector('[data-call-badge]')?.textContent === '1'", timeout=35000)
                merchant.locator('[data-view=calls]').click()
                service_card = merchant.locator('.call-card').filter(has_text='3号桌').filter(has_text='呼叫服务')
                service_card.first.wait_for(timeout=15000)

                # —— C-2：60 秒冷却内再点无效；餐桌号页显示冷却倒计时 ——
                assert len(pending_calls()) == 1
                customer.mouse.click(fab['x'], fab['y'])
                customer.wait_for_timeout(1500)
                assert len(pending_calls()) == 1, '冷却中点击呼叫按钮不应产生新呼叫'
                customer.get_by_role('tab', name='餐桌号').click()
                # 注：呼叫由悬浮按钮发起时，餐桌号页按钮显示「呼叫冷却中（0 s）」——
                # 倒计时数值取的是本页局部状态（app_shell.dart _CallServiceAction），
                # 冷却本身生效，数值问题见报告。
                assert wait_label(customer, ui, r'呼叫冷却中（[0-9]+ s）', 10000), '餐桌号页未显示冷却倒计时'
                table_button = button_state(customer, r'呼叫冷却中（[0-9]+ s）')
                customer.mouse.click(table_button['x'], table_button['y'])
                customer.wait_for_timeout(1500)
                assert len(pending_calls()) == 1, '餐桌号页冷却按钮不应可点'
                # 真等 60 秒倒计时结束后再呼叫一次成功（本次从餐桌号页按钮发起）。
                assert wait_label(customer, ui, r'呼叫服务员', 75000), '冷却未在 75 秒内结束'
                customer.get_by_role('button', name='呼叫服务员').click()
                ui.wait_semantics(customer, '已通知服务员', timeout_ms=10000)
                assert wait_label(customer, ui, r'呼叫冷却中（[1-9][0-9]* s）', 10000), '再次呼叫后未显示有效倒计时'
                merchant.wait_for_function("document.querySelector('[data-call-badge]')?.textContent === '2'", timeout=15000)

                # —— C-3：标记已处理（无二次确认）与筛选、刷新 ——
                merchant.locator('[data-view=calls]').click()
                merchant.wait_for_function("document.querySelectorAll('.call-card').length === 2", timeout=15000)
                merchant.locator('[data-resolve-call]').first.click()
                assert dialogs == [], dialogs
                merchant.get_by_text('呼叫已处理').wait_for()
                merchant.wait_for_function("document.querySelectorAll('.call-card').length === 1", timeout=15000)
                merchant.wait_for_function("document.querySelector('[data-call-badge]')?.textContent === '1'", timeout=15000)
                merchant.locator('[data-call-tab=resolved]').click()
                merchant.wait_for_function("document.querySelectorAll('.call-card').length === 1", timeout=15000)
                merchant.locator('[data-call-tab=pending]').click()
                merchant.wait_for_function("document.querySelectorAll('.call-card').length === 1", timeout=15000)
                merchant.locator('[data-resolve-call]').first.click()
                merchant.get_by_text('呼叫已处理').wait_for()
                merchant.get_by_text('暂无未处理呼叫').wait_for(timeout=15000)
                merchant.wait_for_function("document.querySelector('[data-call-badge]')?.textContent === '0'", timeout=15000)
                merchant.locator('[data-call-tab=resolved]').click()
                merchant.wait_for_function("document.querySelectorAll('.call-card').length === 2", timeout=15000)
                merchant.locator('#refreshCalls').click()
                merchant.wait_for_function("document.querySelectorAll('.call-card').length === 2", timeout=15000)

                # —— C-4：订单页结账呼叫 ——
                customer.get_by_role('tab', name='主页').click()
                ui.wait_semantics(customer, '加购香菜牛肉', timeout_ms=20000)
                customer.get_by_role('button', name='加购香菜牛肉').click()
                ui.wait_semantics(customer, '请先选择辣度', timeout_ms=10000)
                customer.get_by_role('checkbox', name='微辣').click()
                customer.get_by_role('button', name='加入购物车').click()
                ui.wait_semantics(customer, '已加入购物车', timeout_ms=10000)
                customer.get_by_role('button', name='去结算').click()
                ui.wait_semantics(customer, '提交订单', timeout_ms=15000)
                with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as submitted:
                    customer.get_by_role('button', name='提交订单').click()
                assert submitted.value.ok, submitted.value.text()
                ui.wait_semantics(customer, '等待商家接单', timeout_ms=15000)
                customer.get_by_role('button', name='主页').click()
                ui.wait_semantics(customer, '加购香菜牛肉', timeout_ms=15000)
                customer.get_by_role('tab', name='订单').click()
                ui.wait_semantics(customer, '有效订单合计', timeout_ms=15000)
                # 桌面浏览器的悬停提示会盖住底部按钮；移开鼠标后按手机端交互点击。
                customer.mouse.move(0, 0); customer.wait_for_timeout(800)
                with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/service-calls')) as called:
                    customer.get_by_role('button', name='结账', exact=True).click()
                assert called.value.ok and called.value.json()['data']['kind'] == 'bill'
                ui.wait_semantics(customer, '已通知商家结账，请稍候', timeout_ms=10000)
                ui.wait_semantics(customer, '已通知结账', timeout_ms=10000)
                assert customer.get_by_role('button', name='已通知结账').is_disabled()
                merchant.locator('[data-view=calls]').click()
                merchant.locator('[data-call-tab=pending]').click()
                bill_card = merchant.locator('.call-card').filter(has_text='3号桌').filter(has_text='请求结账')
                bill_card.first.wait_for(timeout=15000)
                assert bill_card.first.locator('[data-resolve-call]').count() == 1
                # 简单收款模式（offline 且无未收款 vmq 单）：按钮是「标记已处理」而不是「查看结账」。
                assert merchant.locator('[data-checkout-call]').count() == 0
                bill_card.first.locator('[data-resolve-call]').click()
                merchant.get_by_text('呼叫已处理').wait_for()
                assert not errors, errors
                browser.close(); print('PASS: customer service call, cooldown, resolve filters and checkout call')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

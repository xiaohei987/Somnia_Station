"""Merchant order flow acceptance with a real Flutter customer page on a disposable backend."""
import importlib.util
import json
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
# 对应测试文档 001：O-1～O-5（第 312～316 行）、O-8～O-9（第 319～320 行）。
# 拒单接口流转、toast「订单已完成」、分页、冲突提示与打包单卡片/详情文案已由既有脚本覆盖，不重复。
# 判定基线：docs/test/001 §4.4——拒单原因自 2026-12-11 起选填（O-2 按「其他」留空可拒单断言）。


def main():
    # 只在真正运行时加载 ui_test.py 的语义树辅助函数，被 pytest 收集导入时不产生副作用。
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
                try:
                    merchant_ctx = browser.new_context(service_workers='block')
                    merchant = merchant_ctx.new_page(); errors = []; confirms = []
                    merchant.on('pageerror', lambda error: errors.append(str(error)))
                    merchant.on('dialog', lambda dialog: (confirms.append(dialog.message), dialog.accept()))
                    merchant.goto(base + '/m/')
                    merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                    merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()

                    def wait_toast(text, timeout=5000):
                        # toast 隐藏后 textContent 仍保留，必须连 .show 一起断言才是「正在显示」
                        merchant.wait_for_function("t => { const el = document.getElementById('toast'); return el.classList.contains('show') && el.textContent === t; }", arg=text, timeout=timeout)

                    def card(order_id):
                        return merchant.locator('.order-card:has([data-order-details="' + order_id + '"])')

                    def customer_token():
                        raw = customer.evaluate("() => { const key = Object.keys(localStorage).find(k => k.includes('session_t-a1b2c3')); return key ? localStorage.getItem(key) : null; }")
                        assert raw, '顾客页会话尚未写入 localStorage'
                        data = json.loads(raw)
                        if isinstance(data, str): data = json.loads(data)
                        token = data.get('tableToken') if isinstance(data, dict) else None
                        assert token, '顾客会话缺少 tableToken: %s' % str(raw)[:100]
                        return token

                    def api_order(client_no, diners=2, dining_type='dine_in'):
                        headers = {'Authorization': 'Bearer ' + customer_token()}
                        result = merchant_ctx.request.post(base + '/api/v1/orders', headers=headers, data={
                            'items': [{'dishId': dish['id'], 'skuId': dish_sku, 'quantity': 1, 'confirmedPrice': dish_price}],
                            'diners': diners, 'diningType': dining_type, 'clientOrderNo': client_no}).json()
                        assert result['code'] == 0, result
                        return result['data']

                    def add_spicy_dish():
                        customer.get_by_role('button', name='加购香菜牛肉').click()
                        ui.wait_semantics(customer, '请先选择辣度')
                        customer.get_by_role('checkbox', name='微辣').click()
                        customer.get_by_role('button', name='加入购物车').click()
                        ui.wait_semantics(customer, '已加入购物车')

                    def submit_order():
                        customer.get_by_role('button', name='去结算').click()
                        ui.wait_semantics(customer, '提交订单')
                        with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as sent:
                            customer.get_by_role('button', name='提交订单').click()
                        assert sent.value.ok, sent.value.text()
                        return sent.value.json()['data']

                    def open_orders_tab():
                        # 子页（状态页 / 确认页）先点 AppBar 的「主页」按钮回主壳主页页签，再切「订单」页签
                        home = customer.get_by_role('button', name='主页')
                        if home.count():
                            home.first.click()
                        customer.get_by_role('tab', name='订单').click()

                    def open_order_status(order_id, marker, attempts=3):
                        # 列表 5 秒自刷可能恰好发生在点卡片与落点之间，点错时回列表重试
                        for attempt in range(attempts):
                            ui.click_semantics(customer, order_id)
                            try:
                                ui.wait_semantics(customer, marker, timeout_ms=8000)
                                return
                            except AssertionError:
                                open_orders_tab()
                                ui.wait_semantics(customer, order_id, timeout_ms=10000)
                        raise AssertionError('无法打开订单状态页: ' + order_id)

                    def reject(order_id, reason=None, other_text=None):
                        button = merchant.locator('[data-act=reject][data-id="' + order_id + '"]')
                        button.wait_for(); button.click()
                        sheet = merchant.locator('.sheet.show'); sheet.wait_for()
                        if reason: sheet.locator('[data-reason="' + reason + '"]').click()
                        if other_text is not None: sheet.locator('#rejectOther').fill(other_text)
                        with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/reject')) as sent:
                            sheet.locator('#confirmReject').click()
                        assert sent.value.ok, sent.value.text()
                        merchant.locator('.sheet').wait_for(state='detached')
                        wait_toast('已拒单')
                        return sent.value.json()['data']

                    customer_ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                    customer = customer_ctx.new_page()
                    customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                    customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(customer, '加购香菜牛肉')
                    menu = merchant_ctx.request.get(base + '/api/v1/menu').json()['data']['categories']
                    dish = next(d for c in menu for d in c['dishes'] if d['name'] == '香菜牛肉')
                    dish_sku = dish['skus'][0]['skuId']; dish_price = dish['skus'][0]['price']

                    # —— O-1 堂食下单与拒单 ——
                    add_spicy_dish()
                    order_a = submit_order()
                    assert order_a['status'] == 'pending_accept'
                    ui.wait_semantics(customer, '等待商家接单', timeout_ms=25000)
                    ui.assert_semantics(customer, '请向店员支付', '到收银台支付', '合计')
                    merchant.locator('[data-view=orders]').click()
                    merchant.locator('[data-tab=pending_all]').wait_for()
                    merchant.locator('[data-tab=pending_all]').click()
                    card(order_a['orderId']).first.wait_for()
                    merchant.locator('[data-tab=pending_accept]').click()
                    card(order_a['orderId']).first.wait_for()
                    merchant.locator('[data-view=tables]').click()
                    table_card = merchant.locator('.table-card', has_text='3号桌')
                    table_card.wait_for()
                    assert '就餐中' in table_card.inner_text()
                    merchant.locator('[data-view=orders]').click()
                    merchant.locator('[data-tab=pending_accept]').click()
                    card(order_a['orderId']).first.wait_for()
                    open_orders_tab()
                    ui.wait_semantics(customer, order_a['orderId'], timeout_ms=15000)
                    reject_button = merchant.locator('[data-act=reject][data-id="' + order_a['orderId'] + '"]')
                    reject_button.wait_for(); reject_button.click()
                    sheet = merchant.locator('.sheet.show'); sheet.wait_for()
                    assert sheet.locator('h3').inner_text() == '拒单原因'
                    assert sheet.locator('button[data-reason]').count() == 5
                    active = sheet.locator('button[data-reason].active')
                    assert active.count() == 1 and active.get_attribute('data-reason') == '菜品售罄'
                    assert sheet.locator('label[for=rejectOther]').inner_text() == '原因（最多 100 字）'
                    assert sheet.locator('#rejectOther').count() == 1
                    assert sheet.locator('#confirmReject').inner_text() == '确认拒单'
                    assert sheet.locator('button[data-close]').inner_text() == '取消'
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/reject')) as rejected:
                        sheet.locator('#confirmReject').click()
                    assert rejected.value.ok and rejected.value.json()['data']['rejectReason'] == '菜品售罄'
                    merchant.locator('.sheet').wait_for(state='detached')
                    wait_toast('已拒单')
                    start = time.monotonic()
                    ui.wait_semantics(customer, '商家已取消订单', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    open_order_status(order_a['orderId'], '拒单原因：菜品售罄')
                    ui.assert_semantics(customer, '商家已取消订单')

                    # —— O-2 ①「其他」留空直接拒单；填写原因则展示 ——
                    order_b = api_order('o2-empty-reason')
                    open_orders_tab()
                    ui.wait_semantics(customer, order_b['orderId'], timeout_ms=15000)
                    open_order_status(order_b['orderId'], '等待商家接单')
                    start = time.monotonic()
                    reject(order_b['orderId'], reason='其他')
                    ui.wait_semantics(customer, '商家已取消订单', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    assert not any('拒单原因' in label for label in ui.semantics_labels(customer))
                    order_c = api_order('o2-with-reason')
                    open_orders_tab()
                    ui.wait_semantics(customer, order_c['orderId'], timeout_ms=15000)
                    open_order_status(order_c['orderId'], '等待商家接单')
                    start = time.monotonic()
                    reject(order_c['orderId'], reason='其他', other_text='测试拒单')
                    ui.wait_semantics(customer, '拒单原因：测试拒单', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    # —— O-2 ② 拒单弹层点「取消」不执行 ——
                    order_d = api_order('o2-cancel-noop')
                    open_orders_tab()
                    ui.wait_semantics(customer, order_d['orderId'], timeout_ms=15000)
                    merchant.locator('[data-act=reject][data-id="' + order_d['orderId'] + '"]').click()
                    sheet = merchant.locator('.sheet.show'); sheet.wait_for()
                    sheet.locator('button[data-close]').click()
                    merchant.locator('.sheet').wait_for(state='detached')
                    assert merchant.locator('.order-card:has([data-act=accept][data-id="' + order_d['orderId'] + '"])').count() == 1
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/accept')) as accepted:
                        merchant.locator('[data-act=accept][data-id="' + order_d['orderId'] + '"]').click()
                    assert accepted.value.ok and accepted.value.json()['data']['status'] == 'cooking'
                    assert any(text == '确认接单？接单后开始制作' for text in confirms)

                    # —— O-3 制作中订单的详情 ——
                    merchant.locator('[data-tab=cooking]').click()
                    card_d = card(order_d['orderId']); card_d.wait_for()
                    when_text = card_d.locator('.when').inner_text()
                    assert re.match(r'下单时间：\d{2}:\d{2}$', when_text)  # 当天单按本地时间只显示 时:分
                    assert '已收款' in card_d.inner_text()  # 线下模式接单即视为收款
                    card_d.locator('[data-order-details]').click()
                    dialog = merchant.get_by_role('dialog', name='订单详情')
                    dialog.locator('p', has_text='订单号：').wait_for()
                    detail = dialog.inner_text()
                    assert '订单号：' in detail and '桌台：3号桌' in detail and '状态：' in detail and '制作中' in detail
                    assert '收款：已收款' in detail
                    assert when_text in detail  # 详情下单时间与列表一致
                    assert '人数：2' in detail
                    assert '香菜牛肉（不辣） × 1（¥5.00）' in detail and '¥5.00' in detail
                    assert '整单备注：无' in detail
                    assert '合计：¥5.00' in detail
                    dialog.locator('[data-close]').click()
                    merchant.locator('.sheet').wait_for(state='detached')

                    # —— O-4 出餐完成后的顾客页 ——
                    open_orders_tab()
                    ui.wait_semantics(customer, order_d['orderId'], timeout_ms=15000)
                    open_order_status(order_d['orderId'], '商家正在制作')
                    start = time.monotonic()
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/complete')) as completed:
                        merchant.locator('[data-act=complete][data-id="' + order_d['orderId'] + '"]').click()
                    assert completed.value.ok and completed.value.json()['data']['status'] == 'completed'
                    assert any(text == '确认已出餐完成？' for text in confirms)
                    ui.wait_semantics(customer, '订单已完成，祝您用餐愉快', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    ui.assert_semantics(customer, '再点一些')
                    merchant.locator('[data-tab=completed]').click()
                    card(order_d['orderId']).first.wait_for()
                    merchant.locator('[data-view=tables]').click()
                    table_card = merchant.locator('.table-card', has_text='3号桌')
                    table_card.wait_for()
                    table_card.locator('.table-status.free').wait_for(timeout=10000)
                    assert '未完结 0 单' in table_card.inner_text()
                    assert table_card.locator('[data-settle]').is_disabled()

                    # —— O-5 ① 页签数字与列表一致、最新在前、拒单卡带原因 ——
                    order_e = api_order('o5-counts')
                    open_orders_tab()
                    ui.wait_semantics(customer, order_e['orderId'], timeout_ms=15000)
                    merchant.locator('[data-view=orders]').click()
                    merchant.locator('[data-tab=pending_all]').wait_for()

                    def tab_card_count(key):
                        button = merchant.locator('[data-tab="' + key + '"]')
                        label = button.inner_text()
                        count = int(label.split()[-1]) if ' ' in label else 0
                        button.click()
                        merchant.wait_for_function("n => document.querySelectorAll('.order-card').length === n", arg=count)
                        return count

                    assert tab_card_count('pending_all') == 1  # 待处理 = 待支付 + 待接单
                    assert tab_card_count('pending_accept') == 1
                    assert tab_card_count('cooking') == 0
                    assert tab_card_count('completed') == 1
                    assert tab_card_count('cancelled') == 3
                    cards = merchant.locator('.order-card')
                    assert '拒单原因：测试拒单' in cards.first.inner_text()  # 最新被拒的单在最前
                    cancelled_texts = [cards.nth(index).inner_text() for index in range(3)]
                    # A、C 拒单时填了原因，卡片带「拒单原因：」；B「其他」留空（O-2 口径）不显示
                    assert sum('拒单原因：' in text for text in cancelled_texts) == 2
                    # —— O-5 ② 列表底部两日提示 ——
                    assert merchant.locator('.orders-hint').inner_text() == '仅显示近两天订单（今天与昨天），更早的历史订单不再展示。'
                    # —— O-5 ③ 切走再切回，列表与「待接单 N」自动更新（不点刷新） ——
                    merchant.locator('[data-view=dishes]').click()
                    merchant.locator('#addDishBtn').wait_for()
                    order_f = api_order('o5-auto-refresh')
                    merchant.locator('[data-view=orders]').click()
                    merchant.locator('[data-tab=pending_accept]').click()
                    merchant.wait_for_function("id => Array.from(document.querySelectorAll('.order-card [data-order-details]')).some(el => el.getAttribute('data-order-details') === id)", arg=order_f['orderId'], timeout=10000)
                    merchant.wait_for_function("() => document.getElementById('pendingPill').textContent === '待接单 2'", timeout=10000)
                    # 清理：不留未处理订单
                    reject(order_e['orderId'], reason='门店打烊')
                    reject(order_f['orderId'], reason='暂停接单')

                    # —— O-9 ① 餐桌号页改为打包自取 ——
                    customer.get_by_role('tab', name='餐桌号').click()
                    ui.wait_semantics(customer, '改为打包自取')
                    ui.click_semantics(customer, '改为打包自取')
                    ui.wait_semantics(customer, '订单完成后凭取餐号到取餐口取餐')
                    # 标题从桌号变为「打包自取」：头部卡片文本含「打包自取」且不再含桌号
                    assert any('打包自取' in label and '3号桌' not in label
                               for label in ui.semantics_labels(customer) if label.startswith('XX 烧烤'))
                    # —— O-9 ② 确认页堂食 / 打包自取来回切 ——
                    customer.get_by_role('tab', name='主页').click()
                    ui.wait_semantics(customer, '加购香菜牛肉')
                    add_spicy_dish()
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '提交订单')
                    ui.assert_semantics(customer, '用餐方式', '堂食', '打包自取', '香菜牛肉（微辣）')
                    assert not any('就餐人数' in label for label in ui.semantics_labels(customer))
                    ui.click_semantics(customer, '堂食')
                    ui.wait_semantics(customer, '就餐人数')
                    ui.assert_semantics(customer, '香菜牛肉（微辣）')  # 切换不影响已选菜品
                    ui.click_semantics(customer, '打包自取')
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and any('就餐人数' in label for label in ui.semantics_labels(customer)):
                        customer.wait_for_timeout(200)
                    assert not any('就餐人数' in label for label in ui.semantics_labels(customer))
                    ui.assert_semantics(customer, '香菜牛肉（微辣）')
                    # —— O-9 ③ 打包单提交：取餐号、商家卡与详情 ——
                    with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as sent:
                        customer.get_by_role('button', name='提交订单').click()
                    assert sent.value.ok, sent.value.text()
                    order_h = sent.value.json()['data']
                    assert order_h['diningType'] == 'takeaway' and order_h['pickupNo']
                    ui.wait_semantics(customer, '取餐号', timeout_ms=25000)
                    ui.assert_semantics(customer, order_h['pickupNo'], '请到取餐口取餐', '等待商家接单')
                    merchant.locator('[data-view=orders]').click()
                    card_h = card(order_h['orderId']); card_h.wait_for()
                    assert '打包自取 · ' + order_h['pickupNo'] in card_h.inner_text()
                    assert '3号桌' not in card_h.inner_text()
                    card_h.locator('[data-order-details]').click()
                    dialog = merchant.get_by_role('dialog', name='订单详情')
                    dialog.get_by_text('打包自取 · 取餐号：' + order_h['pickupNo']).wait_for()
                    assert '桌台：' not in dialog.inner_text()
                    dialog.locator('[data-close]').click()
                    merchant.locator('.sheet').wait_for(state='detached')
                    # —— O-9 ④ 打包单状态流转与堂食一致 ——
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/accept')) as accepted:
                        merchant.locator('[data-act=accept][data-id="' + order_h['orderId'] + '"]').click()
                    assert accepted.value.ok and accepted.value.json()['data']['status'] == 'cooking'
                    merchant.locator('[data-tab=cooking]').click()
                    merchant.locator('[data-act=complete][data-id="' + order_h['orderId'] + '"]').wait_for()
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/complete')) as completed:
                        merchant.locator('[data-act=complete][data-id="' + order_h['orderId'] + '"]').click()
                    assert completed.value.ok and completed.value.json()['data']['status'] == 'completed'
                    ui.wait_semantics(customer, '订单已完成，祝您用餐愉快', timeout_ms=10000)

                    # —— O-8 再点一些开新单，两单互不影响 ——
                    open_orders_tab()
                    ui.wait_semantics(customer, order_d['orderId'], timeout_ms=15000)
                    open_order_status(order_d['orderId'], '订单已完成，祝您用餐愉快')
                    customer.get_by_role('button', name='再点一些').click()
                    # 文档 O-8 ①：回到菜单页（主页页签），购物车不带入上一单的菜。
                    # 2026-12-19 之前停在订单页签（001 的 BUG-03 复发）：底栏切页签不改 URL，
                    # 子页回 ?tab=0 时主壳收不到页签变化；现由子页显发回主页请求
                    # （web/lib/ui/pages/home_tab.dart，回归见 web/test/home_tab_return_test.dart）。
                    ui.wait_semantics(customer, '加购香菜牛肉', timeout_ms=10000)
                    ui.assert_semantics(customer, '购物车是空的')
                    # 落点是菜单页而不是仅菜单 Tab 内容可见：底栏「主页」处于选中态。
                    assert customer.get_by_role('tab', name='主页').get_attribute('aria-selected') == 'true'
                    add_spicy_dish()
                    order_g = submit_order()
                    assert order_g['orderId'] != order_d['orderId']
                    ui.wait_semantics(customer, '等待商家接单', timeout_ms=25000)
                    open_orders_tab()
                    ui.wait_semantics(customer, order_g['orderId'], timeout_ms=15000)
                    ui.assert_semantics(customer, '订单已完成，祝您用餐愉快', '等待商家接单')
                    merchant.locator('[data-tab=pending_accept]').click()  # 商家页还停在「制作中」
                    merchant.locator('[data-act=accept][data-id="' + order_g['orderId'] + '"]').wait_for()
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/accept')) as accepted:
                        merchant.locator('[data-act=accept][data-id="' + order_g['orderId'] + '"]').click()
                    assert accepted.value.ok
                    merchant.locator('[data-tab=cooking]').click()
                    merchant.locator('[data-act=complete][data-id="' + order_g['orderId'] + '"]').wait_for()
                    with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/complete')) as completed:
                        merchant.locator('[data-act=complete][data-id="' + order_g['orderId'] + '"]').click()
                    assert completed.value.ok
                    open_orders_tab()
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and any('等待商家接单' in label for label in ui.semantics_labels(customer)):
                        customer.wait_for_timeout(200)
                    assert not any('等待商家接单' in label for label in ui.semantics_labels(customer))
                    ui.assert_semantics(customer, '订单已完成，祝您用餐愉快')
                    assert not errors, errors
                    print('PASS: order flow O-1~O-5 tabs/reject/detail/complete, O-9 takeaway, O-8 re-order')
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

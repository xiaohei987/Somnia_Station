"""Merchant store settings validation and stats cross-checks with an open Flutter page."""
import importlib.util
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, timedelta

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
# 对应测试文档 001：S-1、S-2、S-3（第 345～347 行）、S-5（第 429 行）、G-1、G-2（第 356～357 行）。
# 人数 0 提示、toast「已保存」、下线 toast 与状态、空日期范围、「当前结果：」、失败重试
# 已由 test_merchant_stats_browser.py 覆盖，不重复。
# 已知差异基线：docs/test/001 §4.4——设置页没有营业时间输入项（S 组不涉及）；
# 公告输入框 maxlength=200 截断超长输入，「门店公告不能超过 200 个字」无法从界面触发（S-1）。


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
                    token = merchant.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                    headers = {'Authorization': 'Bearer ' + token}

                    def wait_toast(text, timeout=5000):
                        # toast 隐藏后 textContent 仍保留，必须连 .show 一起断言才是「正在显示」
                        merchant.wait_for_function("t => { const el = document.getElementById('toast'); return el.classList.contains('show') && el.textContent === t; }", arg=text, timeout=timeout)

                    def store_api():
                        return merchant_ctx.request.get(base + '/api/v1/merchant/store', headers=headers).json()['data']

                    def save_settings(name, announcement, diners):
                        merchant.locator('#storeName').fill(name)
                        merchant.locator('#storeAnnouncement').fill(announcement)
                        merchant.locator('#storeDiners').fill(str(diners))
                        merchant.locator('#saveStore').click()

                    def close_out_order(order_id):
                        # 清理：接单（线下模式接单即收款）并出餐完成，不留未处理订单
                        merchant.locator('[data-view=orders]').click()
                        merchant.locator('[data-tab=pending_accept]').click()
                        with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/accept')) as accepted:
                            merchant.locator('[data-act=accept][data-id="' + order_id + '"]').click()
                        assert accepted.value.ok, accepted.value.text()
                        merchant.locator('[data-tab=cooking]').click()
                        merchant.locator('[data-act=complete][data-id="' + order_id + '"]').wait_for()
                        with merchant.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/complete')) as completed:
                            merchant.locator('[data-act=complete][data-id="' + order_id + '"]').click()
                        assert completed.value.ok, completed.value.text()

                    original = store_api()
                    assert original['name'] == 'XX 烧烤' and original['defaultDiners'] == 2 and original['open'] is True
                    customer_ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                    customer = customer_ctx.new_page()
                    customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                    customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(customer, '加购香菜牛肉')
                    menu = merchant_ctx.request.get(base + '/api/v1/menu').json()['data']['categories']
                    dish = next(d for c in menu for d in c['dishes'] if d['name'] == '香菜牛肉')
                    dish_sku = dish['skus'][0]['skuId']; dish_price = dish['skus'][0]['price']

                    def add_spicy_dish():
                        customer.get_by_role('button', name='加购香菜牛肉').click()
                        ui.wait_semantics(customer, '请先选择辣度')
                        customer.get_by_role('checkbox', name='微辣').click()
                        customer.get_by_role('button', name='加入购物车').click()
                        ui.wait_semantics(customer, '已加入购物车')

                    # —— S-1 表单校验：逐项提示且都不保存 ——
                    merchant.locator('[data-view=settings]').click()
                    merchant.locator('#saveStore').wait_for()
                    merchant.locator('#storeName').fill('')
                    merchant.locator('#saveStore').click()
                    wait_toast('门店名称须为 1 至 60 个字')
                    merchant.locator('#storeName').fill(original['name'])
                    merchant.locator('#storeAnnouncement').fill('超' * 210)
                    # §5.6 S-1：公告输入框有 maxlength=200，粘贴 210 字被截断，
                    # 「门店公告不能超过 200 个字」无法从界面触发（001 的 DIFF 条目）。
                    assert len(merchant.locator('#storeAnnouncement').input_value()) == 200
                    merchant.locator('#storeAnnouncement').fill(original['announcement'])
                    merchant.locator('#storeDiners').fill('0')
                    merchant.locator('#saveStore').click()
                    wait_toast('默认人数须为 1 至 20 的整数')
                    merchant.locator('#storeDiners').fill('21')
                    merchant.locator('#saveStore').click()
                    wait_toast('默认人数须为 1 至 20 的整数')
                    restored = store_api()
                    assert restored['name'] == original['name'] and restored['announcement'] == original['announcement']
                    assert restored['defaultDiners'] == original['defaultDiners']

                    # —— S-5 有效边界：1/60 字名称、200 字公告、人数 1/20 都保存成功 ——
                    save_settings('测', original['announcement'], 2)
                    wait_toast('已保存')
                    save_settings('长' * 60, original['announcement'], 2)
                    wait_toast('已保存')
                    save_settings('长' * 60, '公告' * 100, 2)
                    wait_toast('已保存')
                    assert len(merchant.locator('#storeAnnouncement').input_value()) == 200
                    save_settings('长' * 60, '公告' * 100, 1)
                    wait_toast('已保存')
                    save_settings('长' * 60, '公告' * 100, 20)
                    wait_toast('已保存')
                    bounded = store_api()
                    assert bounded['name'] == '长' * 60 and bounded['announcement'] == '公告' * 100
                    assert bounded['defaultDiners'] == 20
                    # 已打开的顾客页 10 秒内同步新名称和公告
                    start = time.monotonic()
                    ui.wait_semantics(customer, '长' * 60, timeout_ms=10000)
                    ui.wait_semantics(customer, '公告' * 100, timeout_ms=10000)
                    assert time.monotonic() - start < 10

                    # —— S-2 保存并同步顾客页；新订单默认人数 3 ——
                    save_settings('XX 烧烤（测试）', '测试公告', 3)
                    wait_toast('已保存')
                    merchant.wait_for_function("() => document.querySelector('.topbar h1').textContent === 'XX 烧烤（测试）'")
                    start = time.monotonic()
                    ui.wait_semantics(customer, 'XX 烧烤（测试）', timeout_ms=10000)
                    ui.wait_semantics(customer, '测试公告', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    add_spicy_dish()
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '提交订单')
                    ui.assert_semantics(customer, '就餐人数')  # 确认页带默认人数（值为门店配置 3）
                    with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as sent:
                        customer.get_by_role('button', name='提交订单').click()
                    assert sent.value.ok, sent.value.text()
                    order_s2 = sent.value.json()['data']
                    assert order_s2['diners'] == 3  # 未手动输入，默认人数来自门店配置
                    ui.wait_semantics(customer, '等待商家接单', timeout_ms=15000)
                    close_out_order(order_s2['orderId'])
                    # 回菜单页：门店横幅只在菜单页 / 餐桌号页展示（状态页不显示）
                    customer.get_by_role('button', name='主页').click()
                    ui.wait_semantics(customer, '加购香菜牛肉')

                    # —— S-3 下线与上线 ——
                    merchant.locator('[data-view=settings]').click()
                    merchant.locator('#storeStatus').wait_for()
                    dialogs_before = len(confirms)
                    merchant.locator('#toggleStore').click()
                    assert len(confirms) == dialogs_before  # 没有二次确认
                    wait_toast('店铺已下线')
                    merchant.wait_for_function("() => document.getElementById('storeStatus').textContent === '门店未营业'")
                    assert '顾客可浏览菜单，暂不能下单' in merchant.locator('.settings-status').inner_text()
                    start = time.monotonic()
                    ui.wait_semantics(customer, '门店未营业，仅可浏览菜单', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    ui.assert_semantics(customer, '加购香菜牛肉')  # 仍能浏览菜单
                    add_spicy_dish()  # 试着提交订单：加购后进确认页
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '门店未营业，暂时无法下单')
                    assert customer.get_by_role('button', name='提交订单').is_disabled()
                    merchant.locator('#toggleStore').click()
                    wait_toast('店铺已上线')
                    merchant.wait_for_function("() => document.getElementById('storeStatus').textContent === '在线营业'")
                    # 恢复可下单：已打开的确认页 10 秒内撤下拦截条、提交恢复可用
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and any('门店未营业' in label for label in ui.semantics_labels(customer)):
                        customer.wait_for_timeout(200)
                    assert not any('门店未营业' in label for label in ui.semantics_labels(customer))
                    submit_button = customer.get_by_role('button', name='提交订单')
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and submit_button.is_disabled():
                        customer.wait_for_timeout(200)
                    assert not submit_button.is_disabled()
                    with customer.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/v1/orders')) as sent:
                        customer.get_by_role('button', name='提交订单').click()
                    assert sent.value.ok, sent.value.text()
                    order_s3 = sent.value.json()['data']
                    ui.wait_semantics(customer, '等待商家接单', timeout_ms=15000)
                    close_out_order(order_s3['orderId'])

                    # —— G-1 概览对照：今日订单 / 已完成 / 已取消 / 客单价 ——
                    today = date.today().strftime('%Y-%m-%d')
                    today_orders = merchant_ctx.request.get(base + '/api/v1/merchant/orders?date=' + today + '&pageSize=100', headers=headers).json()['data']['list']
                    paid = [order for order in today_orders if order['status'] != 'cancelled' and order['paidAt']]
                    expected_revenue = sum(order['amount']['total'] for order in paid)
                    expected_avg = int(expected_revenue / len(paid) + 0.5) if paid else 0
                    merchant.locator('[data-view=stats]').click()
                    merchant.locator('.stat-grid').wait_for()
                    stats = {}
                    for block in merchant.locator('.stat-grid .stat').all():
                        stats[block.locator('.label').inner_text()] = block.locator('.value').inner_text()
                    assert stats['今日订单'] == str(len(today_orders)) + '单'  # 含取消
                    assert stats['今日营收'] == '¥%.2f' % (expected_revenue / 100)
                    assert stats['客单价'] == '¥%.2f' % (expected_avg / 100)  # 营收 ÷ 计入营收订单数
                    expected_completed = sum(order['status'] == 'completed' for order in today_orders)
                    expected_cancelled = sum(order['status'] == 'cancelled' for order in today_orders)
                    assert stats['已完成 / 已取消'] == '%d / %d' % (expected_completed, expected_cancelled)
                    # 与订单页页签一致
                    merchant.locator('[data-view=orders]').click()
                    merchant.locator('[data-tab=completed]').wait_for()
                    assert merchant.locator('[data-tab=completed]').inner_text() == ('已完成 ' + str(expected_completed) if expected_completed else '已完成')
                    assert merchant.locator('[data-tab=cancelled]').inner_text() == ('已取消 ' + str(expected_cancelled) if expected_cancelled else '已取消')

                    # —— G-2 日期范围查询 ——
                    merchant.locator('[data-view=stats]').click()
                    merchant.locator('#queryStats').wait_for()

                    def select_date(prefix, value):
                        year, month, day = value.split('-')
                        merchant.locator('#' + prefix + 'Year').select_option(year)
                        merchant.locator('#' + prefix + 'Month').select_option(month)
                        merchant.locator('#' + prefix + 'Day').select_option(day)

                    def current_result_line():
                        return merchant.locator('p.muted').filter(has_text='当前结果：').inner_text()

                    empty_day = (date.today() - timedelta(days=5)).strftime('%Y-%m-%d')
                    merchant.route('**/merchant/stats/revenue*', lambda route: (time.sleep(.8), route.continue_()))
                    select_date('statsFrom', empty_day)
                    select_date('statsTo', empty_day)
                    merchant.locator('#queryStats').click()
                    merchant.get_by_text('查询中…').wait_for(timeout=3000)  # 查询期间按钮态
                    merchant.get_by_text('该日期范围暂无订单').wait_for(timeout=10000)
                    empty_year, empty_month, empty_day_number = (int(part) for part in empty_day.split('-'))
                    assert current_result_line() == '当前结果：%d年%d月%d日 至 %d年%d月%d日' % (empty_year, empty_month, empty_day_number, empty_year, empty_month, empty_day_number)
                    merchant.unroute('**/merchant/stats/revenue*')
                    # 改回今天：列出每天的营收和订单数
                    today_year, today_month, today_day = (int(part) for part in today.split('-'))
                    select_date('statsFrom', today)
                    select_date('statsTo', today)
                    merchant.locator('#queryStats').click()
                    merchant.wait_for_function("() => Array.from(document.querySelectorAll('.bar-row')).some(el => el.textContent.includes('%d 单'))" % len(today_orders), timeout=10000)
                    row = merchant.locator('.bar-row', has_text=str(len(today_orders)) + ' 单')
                    assert '¥%.2f' % (expected_revenue / 100) in row.inner_text()
                    assert current_result_line() == '当前结果：%d年%d月%d日 至 %d年%d月%d日' % (today_year, today_month, today_day, today_year, today_month, today_day)
                    assert not errors, errors
                    print('PASS: store settings S-1/S-5/S-2/S-3 and stats G-1/G-2')
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

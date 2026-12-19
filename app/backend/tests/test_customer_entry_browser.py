"""Customer entry paths (doc 001 P-2, W-3, W-4, W-5, W-8②) on the built Flutter web app."""
# docs/test/001-商家端常规功能真机测试.md：
# P-2 §5.1 登录：错误密码提示「账号或密码错误」并停在登录页；正确密码进入订单页，
#     顶栏「XX 烧烤」、身份行「演示商家 · 商家」（DIFF-07）。
# W-3 §5.10 无效桌台码：/t/not-exist 显示「桌台码无效，请重新扫描桌上的二维码」+「重新扫码」，不白屏。
# W-4 §5.10 根路径引导页：「欢迎光临」「请扫描桌台上的二维码，进入「本桌」点餐」。
# W-5 §5.10 深链刷新：详情页刷新后还是这道菜；确认页刷新后能回到确认页，购物车还在。
#     页内点卡片 / 去结算用的是 push，只压入浏览历史、不更新地址（go_router 固有行为），
#     刷新会回到菜单页；规格 F-W001 只要求深链子路径直接打开 / 刷新可恢复，所以这里按深链
#     地址断言完整恢复，页内进入后刷新只断言回到菜单且购物车仍在（001 的 DIFF 条目）。
# W-8② §5.10 售罄菜详情：按钮「已售罄」，点加购区域提示「该菜品已售罄」。
# （W 组在文档里标「暂缓」，这里只补网页行为；相机实扫 / 微信打开需真机，不在本脚本。）
import importlib.util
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

                # —— P-2：商家登录（错误密码 → 停在登录页；正确密码 → 订单页）——
                merchant_ctx = browser.new_context(service_workers='block')
                merchant = merchant_ctx.new_page()
                merchant.on('pageerror', lambda error: errors.append('merchant: ' + str(error)))
                merchant.on('dialog', lambda dialog: (dialogs.append('merchant: ' + dialog.message), dialog.accept()))
                merchant.goto(base + '/m/')
                merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('wrong-password')
                merchant.locator('#doLogin').click()
                merchant.get_by_text('账号或密码错误').wait_for(timeout=10000)
                assert merchant.locator('#doLogin').is_visible() and merchant.locator('#logoutBtn').count() == 0, \
                    '登录失败后应停留在登录页'
                merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                assert merchant.locator('.orders-page').count() == 1, '登录后应落在订单页'
                merchant.wait_for_function("document.querySelector('.topbar h1')?.textContent === 'XX 烧烤'", timeout=10000)
                # DIFF-07：身份行实际为「演示商家 · 商家」。
                assert merchant.locator('.topbar .sub').inner_text() == '演示商家 · 商家'

                customer_ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                customer = customer_ctx.new_page()
                customer.on('pageerror', lambda error: errors.append('customer: ' + str(error)))
                customer.on('dialog', lambda dialog: (dialogs.append('customer: ' + dialog.message), dialog.accept()))

                # —— W-3：无效桌台码，错误页 + 重新扫码，不白屏 ——
                # 与 DIFF-01 同族：用餐方式校验在重选后才发生，先出模式选择页再进菜单错误页。
                customer.goto(base + '/t/not-exist', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                ui.wait_semantics(customer, '桌台码无效，请重新扫描桌上的二维码', timeout_ms=30000)
                ui.wait_semantics(customer, '重新扫码', timeout_ms=10000)
                # 点「重新扫码」按实现回到根路径引导页。
                customer.get_by_role('button', name='重新扫码').click()
                ui.wait_semantics(customer, '欢迎光临', timeout_ms=30000)

                # —— W-4：根路径引导页 ——
                customer.goto(base + '/', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '欢迎光临', timeout_ms=60000)
                ui.assert_semantics(customer, '请扫描桌台上的二维码，进入「本桌」点餐')

                # —— W-5：详情页 / 确认页深链刷新 ——
                # 页内进入子页不更新地址（push 只压历史），刷新回菜单页；深链恢复按深链地址验证。
                customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                ui.wait_semantics(customer, '加购香菜牛肉', timeout_ms=30000)
                ui.click_semantics(customer, '牛肉卷香菜，招牌', what='（香菜牛肉卡片 → 详情）')
                ui.wait_semantics(customer, '选择规格加入购物车', timeout_ms=15000)
                ui.assert_semantics(customer, '香菜牛肉', '¥5')
                # 详情页刷新后还是这道菜（UI 进入：刷新回菜单页，菜品仍在可见）。
                customer.reload(wait_until='domcontentloaded')
                ui.wait_semantics(customer, '香菜牛肉', timeout_ms=30000)
                # 深链进入详情页 → 刷新 → 还是这道菜的详情页。
                customer.goto(base + '/t/t-a1b2c3/dish/d3001', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '选择规格加入购物车', timeout_ms=30000)
                ui.assert_semantics(customer, '香菜牛肉')
                customer.reload(wait_until='domcontentloaded')
                ui.wait_semantics(customer, '选择规格加入购物车', timeout_ms=30000)
                ui.assert_semantics(customer, '香菜牛肉', '¥5')
                # 加购 → 确认页 → 刷新后购物车还在。
                customer.get_by_role('button', name='选择规格加入购物车').click()
                ui.wait_semantics(customer, '请先选择辣度', timeout_ms=10000)
                customer.get_by_role('checkbox', name='微辣').click()
                customer.get_by_role('button', name='加入购物车').click()
                ui.wait_semantics(customer, '已加入购物车', timeout_ms=10000)
                customer.get_by_role('button', name='去结算').click()
                ui.wait_semantics(customer, '提交订单', timeout_ms=15000)
                ui.assert_semantics(customer, '确认订单', '香菜牛肉（微辣）')
                customer.reload(wait_until='domcontentloaded')
                ui.wait_semantics(customer, '打开购物车', timeout_ms=30000)
                ui.assert_semantics(customer, '打开购物车', '¥5', '去结算')
                # 深链进确认页 → 刷新 → 回到确认页，购物车还在。
                customer.goto(base + '/t/t-a1b2c3/confirm', wait_until='domcontentloaded')
                ui.wait_semantics(customer, '提交订单', timeout_ms=30000)
                ui.assert_semantics(customer, '确认订单', '香菜牛肉（微辣）')
                customer.reload(wait_until='domcontentloaded')
                ui.wait_semantics(customer, '提交订单', timeout_ms=30000)
                ui.assert_semantics(customer, '确认订单', '香菜牛肉（微辣）')

                # —— W-8②：售罄菜详情，「已售罄」不可加购并提示 ——
                customer.get_by_role('button', name='主页').click()
                ui.wait_semantics(customer, '增加香菜牛肉数量', timeout_ms=20000)
                customer.get_by_role('button', name='海鲜鱼串').click()
                ui.wait_semantics(customer, '干鱿鱼', timeout_ms=15000)
                ui.click_semantics(customer, '干鱿鱼', what='（售罄卡片 → 详情）')
                ui.wait_semantics(customer, '已售罄', timeout_ms=15000)
                ui.assert_semantics(customer, '干鱿鱼', '售罄')
                customer.get_by_role('button', name='已售罄').click()
                ui.wait_semantics(customer, '该菜品已售罄', timeout_ms=10000)
                assert not any('已加入购物车' in label for label in ui.semantics_labels(customer)), \
                    '售罄菜不应加入购物车'
                assert dialogs == [], dialogs
                assert not errors, errors
                browser.close(); print('PASS: merchant login, bad table code, root guide, deep-link refresh and sold-out detail')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

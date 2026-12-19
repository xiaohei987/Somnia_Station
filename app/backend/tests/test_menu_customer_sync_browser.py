"""Open Flutter customer page tracks merchant soldout / status / spec / category edits live."""
# 对应测试文档 001：D-6②、D-7②③、D-8、D-13②、D-14、W-8①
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
    # 只在真正运行时加载 ui_test.py 的语义树辅助函数，被 pytest 收集导入时不产生副作用。
    spec = importlib.util.spec_from_file_location('ui_smoke_helpers', ROOT / 'tests' / 'ui_test.py')
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
    with tempfile.TemporaryDirectory() as data_dir:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try: urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close(); break
                except Exception:
                    if server.poll() is not None: raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else: raise RuntimeError('backend did not start')
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    errors = []
                    merchant_context = browser.new_context(service_workers='block')
                    merchant = merchant_context.new_page()
                    merchant.on('pageerror', lambda error: errors.append(str(error)))
                    merchant.on('dialog', lambda dialog: dialog.accept())
                    merchant.goto(base + '/m/')
                    merchant.locator('#username').fill('manager'); merchant.locator('#password').fill('manager123')
                    merchant.locator('#doLogin').click(); merchant.locator('#logoutBtn').wait_for()
                    token = merchant.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                    headers = {'Authorization': 'Bearer ' + token}
                    # 造数：分类排最后（sort 9），无规格菜 A/B 与必选辣度菜 C（中辣 +2 元）
                    category = merchant_context.request.post(base + '/api/v1/merchant/categories', headers=headers,
                                                             data={'name': '同步分类', 'sort': 9}).json()['data']
                    def create_dish(name, price, description, specs=None, skus=None):
                        body = {'name': name, 'price': price, 'categoryId': category['id'], 'description': description}
                        if specs: body['specs'] = specs; body['skus'] = skus
                        return merchant_context.request.post(base + '/api/v1/merchant/dishes', headers=headers, data=body).json()['data']
                    dish_a = create_dish('同步菜品A', 1250, '同步测试描述A')
                    dish_b = create_dish('同步菜品B', 800, '同步测试描述B')
                    specs = [{'groupId': 'g-spicy', 'name': '辣度', 'required': True,
                              'options': [{'id': 'op-mild', 'name': '微辣', 'priceDelta': 0},
                                          {'id': 'op-mid', 'name': '中辣', 'priceDelta': 200}]}]
                    skus = [{'skuId': 'sku-mild', 'optionIds': ['op-mild']}, {'skuId': 'sku-mid', 'optionIds': ['op-mid']}]
                    dish_c = create_dish('规格菜品C', 1250, '规格测试描述C', specs, skus)
                    merchant.locator('[data-view=dishes]').click(); merchant.locator('.dish-row').first.wait_for()
                    def set_status(dish_id, status):
                        with merchant.expect_response(lambda r: r.request.method == 'PATCH' and r.url.endswith('/dishes/' + dish_id + '/status')) as changed:
                            merchant.locator('.dish-row[data-dish="' + dish_id + '"] [data-set="' + status + '"]').click()
                        assert changed.value.ok, changed.value.text()

                    # 顾客页停在菜单（不刷新，靠 5 秒轮询感知商家改动）
                    customer_context = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                    customer = customer_context.new_page()
                    customer.goto(base + '/t/t-a1b2c3', wait_until='domcontentloaded')
                    ui.wait_semantics(customer, '请选择用餐方式', timeout_ms=60000)
                    customer.get_by_role('button', name='堂食 · 在本桌用餐').click()
                    ui.wait_semantics(customer, '加购香菜牛肉', what='（菜单已渲染）')
                    def open_my_category(tab_name):
                        customer.get_by_role('button', name=tab_name).click()
                    def sync_labels(check, what, timeout_s=10):
                        start = time.monotonic()
                        while time.monotonic() - start < timeout_s:
                            if check(ui.semantics_labels(customer)):
                                elapsed = time.monotonic() - start
                                assert elapsed < 10, '同步耗时 %s 秒' % elapsed
                                return elapsed
                            customer.wait_for_timeout(300)
                        raise AssertionError('semantics 超时: %s' % what)
                    open_my_category('同步分类')
                    ui.wait_semantics(customer, '加购同步菜品A', timeout_ms=10000, what='（同步分类菜品卡片）')

                    # ---- W-8①：在售菜卡片 → 详情页加购成功 ----
                    ui.click_semantics(customer, '同步测试描述B', what='（同步菜品B 卡片）')
                    ui.wait_semantics(customer, '加入购物车', what='（详情页）')
                    assert not any('选择规格加入购物车' in label for label in ui.semantics_labels(customer))
                    customer.get_by_role('button', name='加入购物车').click()
                    ui.wait_semantics(customer, '已加入购物车', timeout_ms=10000)
                    ui.wait_semantics(customer, '减少同步菜品B数量', timeout_ms=10000, what='（返回菜单且 B 已入车）')
                    customer.get_by_role('button', name='减少同步菜品B数量').click()
                    sync_labels(lambda labels: not any('减少同步菜品B数量' in label for label in labels), '购物车清回空')

                    # ---- D-6②：售罄 → 卡片带售罄标注且不能加购，详情显示「已售罄」 ----
                    set_status(dish_a['id'], 'soldout')
                    sync_labels(lambda labels: any('同步菜品A' in label and '售罄' in label for label in labels), '售罄标注')
                    customer.get_by_role('button', name='加购同步菜品A').click()
                    customer.wait_for_timeout(1200)
                    assert not any('已加入购物车' in label for label in ui.semantics_labels(customer))
                    ui.click_semantics(customer, '同步测试描述A', what='（售罄卡片进详情）')
                    ui.wait_semantics(customer, '已售罄', what='（详情页售罄按钮）')
                    customer.get_by_role('button', name='已售罄').click()
                    ui.wait_semantics(customer, '该菜品已售罄', timeout_ms=10000)
                    assert not any('已加入购物车' in label for label in ui.semantics_labels(customer))
                    customer.get_by_role('button', name='主页').click()
                    ui.wait_semantics(customer, '打开购物车', what='（回菜单页）')
                    open_my_category('同步分类')
                    ui.wait_semantics(customer, '加购同步菜品A', timeout_ms=10000)

                    # ---- D-7②③：下架即从菜单消失，上架恢复可见、可加购 ----
                    set_status(dish_a['id'], 'off')
                    sync_labels(lambda labels: not any('同步菜品A' in label for label in labels), '下架后消失')
                    set_status(dish_a['id'], 'on')
                    sync_labels(lambda labels: any('加购同步菜品A' in label for label in labels), '上架恢复可见')
                    customer.get_by_role('button', name='加购同步菜品A').click()
                    ui.wait_semantics(customer, '已加入购物车', timeout_ms=10000)

                    # ---- D-8：购物车里的下架菜 —— 确认页拦截，移除后可提交 ----
                    customer.get_by_role('button', name='打开购物车').click()
                    ui.wait_semantics(customer, '同步菜品A', what='（购物车行）')
                    set_status(dish_a['id'], 'off')
                    sync_labels(lambda labels: any('不可售或规格失效' in label for label in labels), '购物车行售罄标注')
                    customer.get_by_role('button', name='返回修改').click()
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '购物车中含已售罄菜品，请返回购物车移除后再提交', timeout_ms=10000)
                    ui.assert_semantics(customer, '同步菜品A（已售罄）')
                    assert customer.get_by_role('button', name='提交订单').is_disabled()
                    customer.get_by_role('button', name='主页').click()  # 确认页没有「返回修改」，用主页回菜单
                    ui.wait_semantics(customer, '打开购物车', what='（回菜单页）')
                    customer.get_by_role('button', name='打开购物车').click()
                    ui.wait_semantics(customer, '不可售或规格失效', timeout_ms=10000)
                    customer.get_by_role('button', name='减少同步菜品A数量').click()
                    ui.wait_semantics(customer, '购物车是空的', timeout_ms=10000)
                    customer.mouse.click(10, 70)  # 购物车为空时「返回修改」置灰，点遮罩收起面板
                    customer.wait_for_timeout(600)
                    open_my_category('同步分类')
                    ui.wait_semantics(customer, '加购同步菜品B', timeout_ms=10000)
                    customer.get_by_role('button', name='加购同步菜品B').click()
                    ui.wait_semantics(customer, '已加入购物车', timeout_ms=10000)
                    customer.get_by_role('button', name='去结算').click()
                    ui.wait_semantics(customer, '提交订单', what='（确认页）')
                    customer.get_by_role('button', name='提交订单').click()
                    ui.wait_semantics(customer, '等待商家接单', timeout_ms=25000)
                    set_status(dish_a['id'], 'on')  # 测完恢复在售
                    customer.get_by_role('button', name='主页').click()
                    ui.wait_semantics(customer, '打开购物车', what='（回菜单页）')
                    open_my_category('同步分类')
                    ui.wait_semantics(customer, '加购同步菜品A', timeout_ms=10000)

                    # ---- D-13②：必选规格菜点「+」弹规格面板，选「中辣」入车 14.5 元 ----
                    # C 是最后一个分类的最后一道菜：列表底部已为呼叫服务悬浮球留白，真实点击「+」。
                    customer.get_by_role('button', name='加购规格菜品C').click()
                    ui.wait_semantics(customer, '请先选择辣度', what='（规格面板而非直接加购）')
                    customer.wait_for_timeout(400)
                    assert not any('已加入购物车' in label for label in ui.semantics_labels(customer))
                    customer.get_by_role('checkbox', name='中辣').click()
                    ui.wait_semantics(customer, '¥14.5', timeout_ms=10000, what='（面板实时价 = 12.5 + 2）')
                    customer.get_by_role('button', name='加入购物车').click()
                    ui.wait_semantics(customer, '已加入购物车', timeout_ms=10000)
                    customer.get_by_role('button', name='打开购物车').click()
                    ui.wait_semantics(customer, '规格菜品C（中辣）', what='（购物车行带规格）')
                    ui.assert_semantics(customer, '¥14.5')
                    customer.get_by_role('button', name='返回修改').click()

                    # ---- D-14：分类改名 + 排序 0 → 顾客页 10 秒内更新并排到最前 ----
                    merchant.locator('#manageCategories').click()
                    row = merchant.locator('.sheet.show .category-edit').filter(has=merchant.locator('.category-name[value="同步分类"]'))
                    row.locator('.category-name').fill('同步分类B'); row.locator('.category-sort').fill('0')
                    row.locator('[data-category-action=save]').click()
                    merchant.get_by_text('分类已保存', exact=True).wait_for()
                    start = time.monotonic(); ui.wait_semantics(customer, '同步分类B', timeout_ms=10000)
                    assert time.monotonic() - start < 10
                    sync_labels(lambda labels: not any(label == '同步分类' for label in labels), '旧分类名消失')
                    labels = ui.semantics_labels(customer)
                    def first_exact(name):
                        return next((index for index, label in enumerate(labels) if label == name), -1)
                    assert first_exact('同步分类B') >= 0 and first_exact('牛羊猪肉串') >= 0
                    assert first_exact('同步分类B') < first_exact('牛羊猪肉串')
                    merchant.locator('.sheet.show [data-category-close]').click()

                    assert not errors, errors
                    customer_context.close(); merchant_context.close()
                    print('PASS: customer page tracks soldout, off/on, cart guard, spec price and category rename')
                finally:
                    browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

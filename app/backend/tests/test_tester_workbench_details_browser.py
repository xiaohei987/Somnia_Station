"""Tester workbench details beyond test_tester_workbench_browser.py (doc 001 E-1, E-3, E-4, E-5, E-7, E-8, E-10)."""
# docs/test/001-商家端常规功能真机测试.md §5.11（E 组，文档标「暂缓」，按任务只补网页行为）：
# E-1 登录页提示、测试门店顶栏 / 身份行、设置页收款不可用标识。
# E-3 详细生成订单 20+5 笔 → 待接单分页「加载更多」无重复。
# E-4 笔数 21 / 呼叫数量 21 越界提示且不生成；「需要加水」×3 生成。
# E-5 在线状态「检查服务连接」→「商家服务连接可用。」（离线分支已有脚本覆盖）。
# E-7 重置测试数据：确认框列明范围；取消不执行；确定后清空且仍是登录状态。
# E-8 测试门店里接单、菜品售罄、门店改名可正常操作。
# E-10 重置后退出，店长登录无「测试」页签且无测试数据混入。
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
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + '/api/v1/health', timeout=.2).close()
                    break
                except Exception:
                    if server.poll() is not None:
                        raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else:
                raise RuntimeError('backend did not start')
            with sync_playwright() as p:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': path} if path else {}))
                context = browser.new_context(viewport={'width': 320, 'height': 700}, service_workers='block')
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/m/')
                # —— E-1：登录页提示 + 测试员登录的环境标识 ——
                page.get_by_text('测试员：test / test123? · 演示账号：manager / manager123').wait_for()
                page.locator('#username').fill('test')
                page.locator('#password').fill('test123?')
                page.locator('#doLogin').click()
                page.locator('#logoutBtn').wait_for()
                assert page.locator('[data-view=test]').count() == 1, '测试员应比店长多一个「测试」页签'
                page.wait_for_function("document.querySelector('.topbar h1')?.textContent === '测试门店'")
                # 2026-12-19 修复：此前身份行是「测试员 · 测试员 · 测试环境」（显示名与
                # 环境标签里的「测试员」重复，测试文档 004 BUG-07），现为「<显示名> · 测试环境」。
                identity = page.locator('.topbar .sub').inner_text()
                assert identity == '测试员 · 测试环境', identity
                page.locator('[data-view=settings]').click()
                page.get_by_text('测试环境不支持真实收款，以下操作不可用。').wait_for()
                assert page.locator('#wxStatus').inner_text() == '（测试环境不可用）'
                assert page.locator('#aliStatus').inner_text() == '（测试环境不可用）'
                for name in ('#vmqWxImage', '#vmqAliImage', '#savePayment'):
                    assert page.locator(name).is_disabled(), name
                assert page.locator('#listenerStatus').inner_text() == '测试环境不支持真实收款监听。'

                # —— E-3：详细生成订单 20 + 5 笔 → 分页加载 ——
                page.locator('[data-view=test]').click()
                page.locator('details[data-test-form=orders] summary').click()
                page.wait_for_function("document.querySelectorAll('#testDishPicker .test-dish-row').length > 0")
                page.wait_for_function("document.querySelectorAll('#testOrderTable option').length > 1")
                page.locator('#testOrderTable').select_option(index=1)
                dish_check = page.locator('#testDishPicker .test-dish-row input[type=checkbox]').first
                dish_check.check()
                dish_id = dish_check.get_attribute('data-test-dish')
                page.locator('[data-test-dish-qty="' + dish_id + '"]').fill('2')
                page.locator('[data-test-dish-price="' + dish_id + '"]').fill('500')
                page.locator('[data-test-status=pending_accept]').check()
                page.locator('[data-test-status-count=pending_accept]').fill('20')
                page.locator('[data-test-submit=orders]').click()
                page.get_by_text('已生成 20 笔测试订单（待接单 20）').wait_for()
                page.locator('[data-test-status-count=pending_accept]').fill('5')
                page.locator('[data-test-submit=orders]').click()
                page.get_by_text('已生成 5 笔测试订单（待接单 5）').wait_for()
                page.locator('[data-view=orders]').click()
                page.locator('[data-tab=pending_accept]').click()
                page.wait_for_function("() => (document.querySelector('[data-tab=pending_accept]')?.textContent || '').includes('25')", timeout=15000)
                page.wait_for_function("document.querySelectorAll('.order-card').length === 20", timeout=15000)
                assert page.locator('#moreOrders').is_visible(), '超过一页应出现「加载更多」'
                first_card = page.locator('.order-card').first
                card_text = first_card.inner_text()
                assert '3号桌' in card_text and '×2' in card_text and '¥10.00' in card_text, card_text
                def order_ids():
                    return page.evaluate("Array.from(document.querySelectorAll('[data-order-details]')).map(b => b.getAttribute('data-order-details'))")
                ids = order_ids()
                assert len(ids) == 20 and len(set(ids)) == 20
                page.locator('#moreOrders').click()
                page.wait_for_function("document.querySelectorAll('.order-card').length === 25", timeout=15000)
                ids_after = order_ids()
                assert len(ids_after) == 25 and len(set(ids_after)) == 25, '加载更多后不应出现重复订单'

                # —— E-4：笔数越界提示且不生成；「需要加水」×3 ——
                page.locator('[data-view=test]').click()
                page.locator('details[data-test-form=orders] summary').click()
                page.wait_for_function("document.querySelectorAll('#testDishPicker .test-dish-row').length > 0")
                page.locator('[data-test-status=pending_accept]').check()
                page.locator('[data-test-status-count=pending_accept]').fill('21')
                page.locator('[data-test-submit=orders]').click()
                page.wait_for_function("document.getElementById('testResult').textContent === '状态笔数须为 1～20 的整数'")
                page.locator('details[data-test-form=call] summary').click()
                page.locator('#testCallKind').select_option('water')
                page.locator('#testCallCount').fill('3')
                page.locator('[data-test-submit=call]').click()
                page.get_by_text('已生成 3 条「需要加水」待处理测试呼叫').wait_for()
                page.locator('[data-view=calls]').click()
                page.wait_for_function("document.querySelectorAll('.call-card').length === 3", timeout=15000)
                assert page.locator('.call-card', has_text='请求加水').count() == 3
                page.locator('[data-view=test]').click()
                page.locator('details[data-test-form=call] summary').click()
                page.locator('#testCallKind').select_option('water')
                page.locator('#testCallCount').fill('21')
                page.locator('[data-test-submit=call]').click()
                page.wait_for_function("document.getElementById('testResult').textContent === '生成数量须为 1～20 的整数'")
                page.locator('[data-view=calls]').click()
                page.wait_for_function("document.querySelectorAll('.call-card').length === 3", timeout=15000)

                # —— E-5：在线状态下「检查服务连接」 ——
                page.locator('[data-view=test]').click()
                page.locator('#testConnection').click()
                page.wait_for_function("document.getElementById('testResult').textContent === '商家服务连接可用。'")

                # —— E-8：测试门店里接单、菜品售罄、门店改名 ——
                page.locator('[data-view=orders]').click()
                target = page.locator('.order-card').first
                target.wait_for()
                order_id = target.locator('[data-order-details]').get_attribute('data-order-details')
                seen_dialogs = []
                page.once('dialog', lambda dialog: (seen_dialogs.append(dialog.message), dialog.accept()))
                target.locator('[data-act=accept]').click()
                assert seen_dialogs == ['确认接单？接单后开始制作'], seen_dialogs
                page.get_by_text('已接单，开始制作').wait_for()
                page.wait_for_function("id => !Array.from(document.querySelectorAll('[data-order-details]')).some(b => b.getAttribute('data-order-details') === id)", arg=order_id, timeout=15000)
                page.locator('[data-tab=cooking]').click()
                page.wait_for_function("id => Array.from(document.querySelectorAll('[data-order-details]')).some(b => b.getAttribute('data-order-details') === id)", arg=order_id, timeout=15000)
                page.locator('[data-view=dishes]').click()
                page.locator('.dish-row').first.wait_for()
                dish_row_id = page.locator('.dish-row').first.get_attribute('data-dish')
                page.locator('.dish-row[data-dish="' + dish_row_id + '"] [data-set=soldout]').click()
                page.get_by_text('已更新', exact=True).wait_for()
                page.wait_for_function("id => document.querySelector('.dish-row[data-dish=\"'+id+'\"] [data-set=soldout]')?.classList.contains('soldout')", arg=dish_row_id)
                page.locator('[data-view=settings]').click()
                page.locator('#storeName').wait_for()
                page.locator('#storeName').fill('测试门店（改名）')
                page.locator('#saveStore').click()
                page.get_by_text('已保存', exact=True).wait_for()
                page.wait_for_function("document.querySelector('.topbar h1')?.textContent === '测试门店（改名）'")
                page.locator('#storeName').fill('测试门店')
                page.locator('#saveStore').click()
                page.get_by_text('已保存', exact=True).wait_for()
                page.wait_for_function("document.querySelector('.topbar h1')?.textContent === '测试门店'")

                # —— E-7：重置测试数据（确认框 → 取消 → 确定）——
                page.locator('[data-view=test]').click()
                seen_reset_dialogs = []
                page.once('dialog', lambda dialog: (seen_reset_dialogs.append(dialog.message), dialog.dismiss()))
                page.locator('[data-test-action=reset]').click()
                assert seen_reset_dialogs, '重置应有确认框'
                reset_message = seen_reset_dialogs[0]
                for keyword in ('订单', '呼叫', '桌台', '菜品', '分类', '会话', '统计来源'):
                    assert keyword in reset_message, reset_message
                # 取消后数据不变：待接单 24（25 - 1 已接单）、3 条请求加水。
                page.locator('[data-view=orders]').click()
                page.wait_for_function("() => (document.querySelector('[data-tab=pending_accept]')?.textContent || '').includes('24')", timeout=15000)
                page.locator('[data-view=calls]').click()
                page.wait_for_function("document.querySelectorAll('.call-card').length === 3", timeout=15000)
                page.locator('[data-view=test]').click()
                seen_confirm_dialogs = []
                page.once('dialog', lambda dialog: (seen_confirm_dialogs.append(dialog.message), dialog.accept()))
                page.locator('[data-test-action=reset]').click()
                assert seen_confirm_dialogs, '重置应有确认框'
                page.get_by_text('测试数据已重置，已恢复示例菜品和桌台').wait_for()
                page.locator('[data-view=orders]').click()
                page.get_by_text('暂无订单').wait_for(timeout=15000)
                page.locator('[data-view=calls]').click()
                page.get_by_text('暂无未处理呼叫').wait_for(timeout=15000)
                assert page.locator('#logoutBtn').is_visible(), '重置后应保持登录状态'

                # —— E-10：重置后退出，店长登录无「测试」页签、无测试数据 ——
                page.locator('#logoutBtn').click()
                page.locator('#doLogin').wait_for()
                page.locator('#username').fill('manager')
                page.locator('#password').fill('manager123')
                page.locator('#doLogin').click()
                page.locator('#logoutBtn').wait_for()
                assert page.locator('[data-view=test]').count() == 0, '店长不应有「测试」页签'
                page.wait_for_function("document.querySelector('.topbar h1')?.textContent === 'XX 烧烤'")
                page.get_by_text('暂无订单').wait_for(timeout=15000)
                page.locator('[data-view=calls]').click()
                page.get_by_text('暂无未处理呼叫').wait_for(timeout=15000)
                body_text = page.locator('body').inner_text()
                assert '测试订单' not in body_text and '测试呼叫' not in body_text and '请求加水' not in body_text
                assert not errors, errors
                browser.close(); print('PASS: tester workbench details, pagination, limits, reset scope and data isolation')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__':
    main()

"""Exercise the real test workbench with a disposable backend and browser."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

from test_tester_cache_upgrade import service_worker_versions, wait_for_cache

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = directory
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
                context = browser.new_context(viewport={'width': 320, 'height': 700})
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/m/')
                page.locator('#username').fill('test')
                page.locator('#password').fill('test123?')
                page.locator('#doLogin').click()
                page.locator('#logoutBtn').wait_for()
                assert page.locator('[data-view=test]').count() == 1
                page.locator('[data-view=calls]').click()
                page.wait_for_function("document.querySelector('#listenerHint')?.textContent.includes('测试环境不支持真实收款监听')")
                assert page.locator('#vmqIndicator').is_disabled()
                page.locator('[data-view=settings]').click()
                for name in ('#vmqWxImage', '#vmqAliImage', '#savePayment', '#listenerReview', '#listenerRevoke', '#listenerEvents'):
                    assert page.locator(name).is_disabled(), name
                page.locator('[data-view=test]').click()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.route('**/api/v1/merchant/test-tools/operations', lambda route: route.abort())
                page.locator('[data-test-action=examples]').click()
                page.get_by_text('查询或重试未完成操作').wait_for()
                assert page.evaluate("""() => {
                    const result = document.querySelector('#testResult').getBoundingClientRect();
                    const recover = document.querySelector('#testRecover').getBoundingClientRect();
                    const nav = document.querySelector('.tabbar').getBoundingClientRect();
                    return result.top >= 0 && recover.bottom <= nav.top;
                }""")
                page.unroute('**/api/v1/merchant/test-tools/operations')
                page.locator('#testRecover').click()
                page.get_by_text('已生成测试分类、菜品和桌台').wait_for()
                page.locator('#testAlert').click()
                page.get_by_text('后台推送和声音是否可用无法仅通过此检查确认', exact=False).wait_for()
                context.set_offline(True)
                page.locator('#testConnection').click()
                page.get_by_text('服务不可用或无法判断', exact=False).wait_for()
                context.set_offline(False)
                page.wait_for_function("!!navigator.serviceWorker.controller")
                versions = service_worker_versions()
                wait_for_cache(page, versions['cache'])
                # 缓存名在 install 开始就出现，条目可能仍在写入；轮询确认壳资源已就位。
                for _ in range(100):
                    if page.evaluate("caches.open('%s').then(c => c.match('/static/merchant/%s')).then(Boolean)" % (versions['cache'], versions['asset'])):
                        break
                    time.sleep(.2)
                else:
                    raise AssertionError('cached shell missing %s; keys=%s; urls=%s' % (
                        versions['asset'], page.evaluate('caches.keys()'),
                        page.evaluate("caches.open('%s').then(c => c.keys()).then(ks => ks.map(k => k.url))" % versions['cache'])))
                session_before = page.evaluate("localStorage.getItem('somnia:merchant:session')")
                context.set_offline(True)
                page.reload()
                page.locator('#retryBoot').wait_for()
                assert page.evaluate("localStorage.getItem('somnia:merchant:session')") == session_before
                context.set_offline(False)
                # 恢复网络时页面可能已自动重试并移除按钮。
                page.evaluate("document.querySelector('#retryBoot')?.click()")
                page.locator('[data-view=test]').wait_for()
                page.locator('[data-view=test]').click()
                page.locator('[data-test-action=orders]').click()
                page.get_by_text('已生成待接单、制作中、已完成和已取消测试订单').wait_for()
                page.locator('[data-view=orders]').click()
                page.get_by_text('测试订单', exact=False).first.wait_for()
                page.locator('[data-view=test]').click()
                page.locator('[data-test-action=call]').click()
                page.get_by_text('已生成待处理测试呼叫').wait_for()
                page.locator('[data-view=calls]').click()
                page.get_by_text('测试呼叫', exact=False).first.wait_for()
                page.locator('[data-view=test]').click()
                # 详细参数表单：示例菜品与桌台
                page.locator('details[data-test-form=examples] summary').click()
                page.locator('#testDishName').fill('烤串详单')
                page.locator('#testDishPrice').fill('900')
                page.locator('#testDishCount').fill('2')
                page.locator('#testTableSeats').fill('6')
                page.locator('#testTableCount').fill('2')
                page.locator('[data-test-submit=examples]').click()
                page.get_by_text('已生成 2 道测试菜品「烤串详单 1、烤串详单 2」（900 分，在售）').wait_for()
                page.locator('[data-view=dishes]').click()
                page.get_by_text('烤串详单 1', exact=False).first.wait_for()
                page.locator('[data-view=test]').click()
                # 详细参数表单：指定菜品、数量、单价覆盖、状态子集与备注的订单
                page.locator('details[data-test-form=orders] summary').click()
                dish_row = page.locator('.test-dish-row', has_text='烤串详单 1').first
                dish_row.locator('input[type=checkbox]').check()
                dish_id = dish_row.locator('input[type=checkbox]').get_attribute('data-test-dish')
                page.locator('[data-test-dish-qty="' + dish_id + '"]').fill('3')
                page.locator('[data-test-dish-price="' + dish_id + '"]').fill('500')
                page.locator('[data-test-status=pending_accept]').check()
                page.locator('[data-test-status-count=pending_accept]').fill('2')
                page.locator('#testOrderNote').fill('详细订单备注')
                page.locator('[data-test-submit=orders]').click()
                page.get_by_text('已生成 2 笔测试订单（待接单 2）').wait_for()
                page.locator('[data-view=orders]').click()
                page.get_by_text('详细订单备注', exact=False).first.wait_for()
                page.get_by_text('×3').first.wait_for()
                page.get_by_text('¥15.00').first.wait_for()
                page.locator('[data-view=test]').click()
                # 详细呼叫断网恢复：未完成记录须携带生成参数，重试按原参数重放
                page.route('**/api/v1/merchant/test-tools/operations', lambda route: route.abort())
                page.locator('details[data-test-form=call] summary').click()
                page.locator('#testCallKind').select_option('water')
                page.locator('#testCallNote').fill('详细呼叫备注')
                page.locator('#testCallCount').fill('2')
                page.locator('[data-test-submit=call]').click()
                page.get_by_text('查询或重试未完成操作').wait_for()
                assert page.evaluate("""() => {
                    const result = document.querySelector('#testResult').getBoundingClientRect();
                    const recover = document.querySelector('#testRecover').getBoundingClientRect();
                    const nav = document.querySelector('.tabbar').getBoundingClientRect();
                    return result.top >= 0 && recover.bottom <= nav.top;
                }""")
                page.unroute('**/api/v1/merchant/test-tools/operations')
                page.locator('#testRecover').click()
                page.get_by_text('已生成 2 条「需要加水」待处理测试呼叫').wait_for()
                page.locator('[data-view=calls]').click()
                page.get_by_text('详细呼叫备注', exact=False).first.wait_for()
                page.locator('[data-view=test]').click()
                page.once('dialog', lambda dialog: dialog.dismiss())
                page.locator('[data-test-action=reset]').click()
                assert page.locator('#testResult').inner_text() == ''
                page.once('dialog', lambda dialog: dialog.accept())
                page.locator('[data-test-action=reset]').click()
                page.get_by_text('测试数据已重置，已恢复示例菜品和桌台').wait_for()
                page.reload()
                page.locator('#logoutBtn').wait_for()
                assert page.locator('[data-view=test]').count() == 1
                manager_context = browser.new_context(viewport={'width': 320, 'height': 700}, service_workers='block')
                manager = manager_context.new_page()
                manager.goto(base + '/m/')
                manager.locator('#username').fill('manager')
                manager.locator('#password').fill('manager123')
                manager.locator('#doLogin').click()
                manager.locator('#logoutBtn').wait_for()
                assert manager.locator('[data-view=test]').count() == 0
                common_controls = {
                    'orders': ('#orderSeg', '#refreshOrders'),
                    'dishes': ('#manageCategories', '#dishSearch', '#dishFilter'),
                    'tables': ('#addTableBtn', '.table-summary'),
                    'calls': ('#vmqIndicator', '#callSeg', '#refreshCalls'),
                    'stats': ('.stat-grid',),
                    'settings': ('#toggleStore', '#storeName', '#storeAnnouncement', '#storeDiners', '#saveStore', '#muteAlerts'),
                }
                for view in ('orders', 'dishes', 'tables', 'calls', 'stats', 'settings'):
                    page.locator(f'[data-view={view}]').click()
                    manager.locator(f'[data-view={view}]').click()
                    assert page.locator('.page-heading h2').inner_text() == manager.locator('.page-heading h2').inner_text()
                    assert page.locator(f'.{view}-page').count() == manager.locator(f'.{view}-page').count()
                    for selector in common_controls[view]:
                        page.locator(selector).wait_for()
                        manager.locator(selector).wait_for()
                        assert page.locator(selector).count() == manager.locator(selector).count() == 1, (view, selector)
                    for current in (page, manager):
                        text = current.locator('body').inner_text()
                        assert not any(label in text for label in ('员工管理', '店员管理', '员工账号'))
                for selector in ('#vmqWxImage', '#vmqAliImage', '#savePayment', '#listenerReview', '#listenerRevoke', '#listenerEvents'):
                    assert page.locator(selector).count() == manager.locator(selector).count() == 1
                manager.locator('#logoutBtn').click()
                manager.locator('#username').fill('test')
                manager.locator('#password').fill('test123?')
                manager.locator('#doLogin').click()
                manager.locator('[data-view=test]').wait_for()
                manager.locator('[data-view=settings]').click()
                assert manager.locator('#listenerStatus').inner_text() == '测试环境不支持真实收款监听。'
                assert manager.evaluate('window.somniaRefreshListenerStatus == null')
                manager_context.close()
                assert not errors, errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == '__main__':
    main()

"""Merchant settings and statistics UI checks against an isolated backend."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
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
            import sqlite3
            conn = sqlite3.connect(str(Path(data_dir) / 'somnia.db'))
            now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            for suffix, name, quantity in [('a', '排行旧名', 2), ('b', '排行新名', 3)]:
                conn.execute("INSERT INTO orders (id,no,store_id,table_id,table_session_id,status,total_cents,paid_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             ('stats-' + suffix, 'STATS-' + suffix, 's01', 'test-table', 'stats-session-' + suffix,
                              'completed', quantity * 100, now, now, now))
                conn.execute("INSERT INTO order_items (order_id,dish_id,name,price_cents,quantity,subtotal_cents) VALUES (?,?,?,?,?,?)",
                             ('stats-' + suffix, 'stats-dish', name, 100, quantity, quantity * 100))
            conn.commit(); conn.close()
            with sync_playwright() as p:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                ctx = browser.new_context(service_workers='block'); page = ctx.new_page(); errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/m/'); page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=stats]').click(); page.locator('#queryStats').wait_for()
                today_top = page.locator('.card', has_text='今日菜品 TOP')
                assert today_top.locator('.bar-row').count() == 1
                assert today_top.locator('.bar-row').inner_text().replace('\n', ' ').strip() == '排行新名 5'
                def set_date(prefix, value):
                    for part, val in zip(('Year', 'Month', 'Day'), value.split('-')):
                        page.locator('#' + prefix + part).select_option(val)
                assert page.locator('#statsFromMonth option:checked').inner_text().endswith('月')
                set_date('statsFrom', '2026-02-30'); page.locator('#queryStats').click()
                page.get_by_text('请选择有效日期，开始日期不能晚于结束日期').wait_for()
                set_date('statsFrom', '2026-11-05'); set_date('statsTo', '2026-11-04')
                page.locator('#queryStats').click(); page.get_by_text('请选择有效日期，开始日期不能晚于结束日期').wait_for()
                set_date('statsFrom', '2026-10-01'); set_date('statsTo', '2026-10-05')
                page.locator('#queryStats').click(); page.get_by_text('当前结果：2026年10月1日 至 2026年10月5日').wait_for()
                page.get_by_text('该日期范围暂无订单').wait_for()
                def stats_unavailable(route):
                    route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"暂不可用"}')
                ctx.route('**/merchant/stats/revenue*', stats_unavailable)
                set_date('statsFrom', '2026-10-06'); set_date('statsTo', '2026-10-07')
                page.locator('#queryStats').click(); page.get_by_text('下方为上次查询结果', exact=False).wait_for()
                page.get_by_text('当前结果：2026年10月1日 至 2026年10月5日').wait_for()
                ctx.unroute('**/merchant/stats/revenue*', stats_unavailable)
                page.locator('#retryStats').click(); page.get_by_text('当前结果：2026年10月6日 至 2026年10月7日').wait_for()
                page.locator('[data-view=settings]').click(); page.locator('#saveStore').wait_for()
                page.locator('#storeDiners').fill('0'); page.locator('#saveStore').click()
                page.get_by_text('默认人数须为 1 至 20 的整数').wait_for()
                page.locator('#storeName').fill('测试门店'); page.locator('#storeDiners').fill('6')
                writes = []
                def save(route):
                    if route.request.method == 'PUT': writes.append(1); time.sleep(.3)
                    route.continue_()
                ctx.route('**/merchant/store', save)
                page.locator('#saveStore').evaluate('(button) => {button.click(); button.click();}')
                page.get_by_text('已保存', exact=True).wait_for(); assert len(writes) == 1
                ctx.unroute('**/merchant/store', save)
                page.locator('[data-view=orders]').click(); page.locator('[data-view=settings]').click()
                page.wait_for_function("document.querySelector('#storeName')?.value === '测试门店'")
                page.locator('#toggleStore').click(); page.get_by_text('店铺已下线').wait_for()
                assert page.locator('#storeStatus').inner_text() == '门店未营业'
                page.reload(); page.locator('[data-view=settings]').click(); page.locator('#toggleStore').wait_for()
                assert page.locator('#storeStatus').inner_text() == '门店未营业'
                def save_unavailable(route):
                    if route.request.method == 'PUT': route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"保存失败"}')
                    else: route.continue_()
                ctx.route('**/merchant/store', save_unavailable)
                page.locator('#toggleStore').click(); page.get_by_text('状态更新失败，请刷新后确认并重试').wait_for()
                assert page.locator('#storeStatus').inner_text() == '门店未营业'
                page.locator('#storeName').fill('保留输入'); page.locator('#saveStore').click(); page.get_by_text('保存失败').wait_for()
                assert page.locator('#storeName').input_value() == '保留输入'
                assert not errors, errors
                browser.close(); print('PASS: statistics ranges and errors; store validation and persistence')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

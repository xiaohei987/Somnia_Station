"""007 变更浏览器验收：店长与测试员订单页同口径只显示近两天订单。

使用一次性本地后端（临时数据目录）与真实 H5：
- 近两天窗口内的订单（昨天 23:59）显示，前天 00:01 的旧订单在所有页签不出现；
- 页面说明文字与角标/列表条数一致；
- 测试员与店长同一 H5 表现一致，测试门店数据互相隔离。
"""
import http.client
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
TEST_STORE_ID = 'somnia_isolated_test_store'
# 本机回环健康检查固定走 HTTP + 127.0.0.1，端口来自临时套接字
HEALTH_HOST = '127.0.0.1'
HEALTH_PATH = '/api/v1/health'


def local_utc(days_ago: int, hour: int, minute: int) -> str:
    """构造 N 天前门店本地时刻（默认 UTC+8）的 UTC ISO，与后端切日口径一致。"""
    tz = timezone(timedelta(minutes=480))
    moment = datetime.now(timezone.utc).astimezone(tz) - timedelta(days=days_ago)
    point = datetime(moment.year, moment.month, moment.day, hour, minute, tzinfo=tz)
    return point.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def seed_orders(db_path: Path) -> None:
    """向后端数据库直接写入跨日边界订单（WAL 模式支持后端运行期间并发写入）。"""
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    conn = sqlite3.connect(str(db_path), timeout=15)
    tables = [
        ('bt-old', 's01', '前天旧桌A'), ('bt-new', 's01', '昨夜新桌A'),
        ('bt-told', TEST_STORE_ID, '测试旧桌B'), ('bt-tnew', TEST_STORE_ID, '测试新桌B'),
    ]
    for table_id, store_id, name in tables:
        conn.execute(
            "INSERT OR IGNORE INTO dining_tables (id,store_id,name,table_code,seats,status,enabled,sort,created_at,updated_at)"
            " VALUES (?,?,?,?,4,'free',1,0,?,?)", (table_id, store_id, name, 'code-' + table_id, stamp, stamp))
    orders = [
        ('B-M-OLD', 's01', 'bt-old', 'pending_accept', local_utc(2, 0, 1)),
        ('B-M-NEW', 's01', 'bt-new', 'pending_accept', local_utc(1, 23, 59)),
        ('B-M-DONE', 's01', 'bt-new', 'completed', local_utc(1, 12, 0)),
        ('B-T-OLD', TEST_STORE_ID, 'bt-told', 'pending_accept', local_utc(2, 0, 1)),
        ('B-T-NEW', TEST_STORE_ID, 'bt-tnew', 'pending_accept', local_utc(1, 23, 59)),
    ]
    for no, store_id, table_id, status, created_at in orders:
        conn.execute(
            "INSERT OR IGNORE INTO orders (id,no,store_id,table_id,table_session_id,status,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)", ('id-' + no, no, store_id, table_id, 'ts-' + no, status, created_at, created_at))
    conn.commit()
    conn.close()


def wait_backend(port: int) -> None:
    """等待本机回环后端健康检查就绪（固定 127.0.0.1 + HTTP，端口为临时套接字分配值）。"""
    assert isinstance(port, int) and 1024 <= port <= 65535
    for _ in range(100):
        conn = http.client.HTTPConnection(HEALTH_HOST, port, timeout=.5)
        try:
            conn.request('GET', HEALTH_PATH)
            response = conn.getresponse()
            response.read()
            if response.status == 200:
                return
        except Exception:
            pass
        finally:
            conn.close()
        time.sleep(.1)
    raise RuntimeError('Backend did not start')


def login(page, base: str, username: str, password: str) -> None:
    page.goto(base + '/m/')
    page.locator('#username').fill(username)
    page.locator('#password').fill(password)
    page.locator('#doLogin').click()
    page.locator('#logoutBtn').wait_for()


def open_orders(page) -> None:
    page.locator('[data-view=orders]').click()
    page.locator('.orders-hint').wait_for()
    assert '近两天' in page.locator('.orders-hint').inner_text()
    page.wait_for_function("document.querySelectorAll('[data-order-details]').length > 0")


def assert_card(page, table_name: str, visible: bool) -> None:
    count = page.locator('.order-card', has_text=table_name).count()
    assert (count == 1) == visible, (table_name, visible, count)


def main():
    with tempfile.TemporaryDirectory() as data_dir:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = 'http://127.0.0.1:%d' % port
        try:
            wait_backend(port)
            seed_orders(Path(data_dir) / 'somnia.db')
            with sync_playwright() as playwright:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = playwright.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                context = browser.new_context(viewport={'width': 320, 'height': 700}, service_workers='block')
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))

                # 店长：默认页签只看到近两天订单，旧订单在任何页签都不出现
                login(page, base, 'manager', 'manager123')
                open_orders(page)
                assert_card(page, '前天旧桌A', False)
                assert_card(page, '昨夜新桌A', True)
                assert '待接单 1' in page.locator('#pendingPill').inner_text()
                badge = page.locator('[data-tab=pending_all]').inner_text()
                assert '待处理 1' in badge, badge
                for tab in ('pending_accept', 'cooking', 'completed', 'cancelled'):
                    page.locator('[data-tab=%s]' % tab).click()
                    page.wait_for_timeout(300)
                    assert_card(page, '前天旧桌A', False)
                page.locator('[data-tab=completed]').click()
                page.wait_for_timeout(300)
                assert_card(page, '昨夜新桌A', True)   # 昨天 12:00 的完成单仍在窗口内

                # 测试员：同一 H5、同一口径；测试门店只看自己的近两天订单
                page.locator('#logoutBtn').click()
                page.locator('#doLogin').wait_for()
                login(page, base, 'test', 'test123?')
                open_orders(page)
                assert_card(page, '测试旧桌B', False)
                assert_card(page, '测试新桌B', True)
                assert page.locator('.order-card', has_text='昨夜新桌A').count() == 0
                assert page.locator('.order-card', has_text='前天旧桌A').count() == 0
                assert '待接单 1' in page.locator('#pendingPill').inner_text()

                assert not errors, errors
                browser.close()
                print('PASS: manager and tester order pages share the recent-two-days window with store isolation')
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == '__main__':
    main()

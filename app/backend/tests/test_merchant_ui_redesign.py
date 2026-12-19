"""F-M009 视觉与交互改版验收：设计令牌、对比度、触控目标、弹窗可达性与断点。

Runs against a disposable local backend (loopback only) with mocked API responses.
"""
import os
from pathlib import Path
import http.client
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]

CONTRAST_JS = """
(sels) => {
  const lum = (css) => {
    const m = (css.match(/[\\d.]+/g) || []).map(Number);
    const f = (c) => c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    const r = m[0] / 255, g = m[1] / 255, b = m[2] / 255;
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const bgOf = (el) => {
    let node = el;
    while (node && node !== document.documentElement) {
      const c = getComputedStyle(node).backgroundColor;
      const m = (c.match(/[\\d.]+/g) || []).map(Number);
      if (m.length >= 3 && (m.length < 4 || m[3] > 0)) return c;
      node = node.parentElement;
    }
    return getComputedStyle(document.body).backgroundColor;
  };
  const one = (el) => {
    const cs = getComputedStyle(el);
    const l1 = lum(cs.color), l2 = lum(bgOf(el));
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const out = {};
  for (const [name, sel] of Object.entries(sels)) {
    const el = document.querySelector(sel);
    out[name] = el ? one(el) : null;
  }
  return out;
}
"""

TAG_PROBE_JS = """
() => {
  // 用真实样式类构造探针元素，测得实际渲染色（不含业务数据）。
  const probe = (cls, parentCls) => {
    const host = document.createElement('div');
    host.className = parentCls || '';
    host.style.position = 'absolute'; host.style.visibility = 'hidden';
    const el = document.createElement(cls === 'input' ? 'input' : 'span');
    if (cls !== 'input') el.className = cls;
    el.textContent = '测';
    host.appendChild(el); document.body.appendChild(host);
    const cs = getComputedStyle(el);
    const opaque = (c) => { const m = (c.match(/[\\d.]+/g) || []).map(Number);
      return m.length >= 3 && (m.length < 4 || m[3] > 0); };
    let bg = null, node = el;
    while (node && node !== document.documentElement) {
      const c = getComputedStyle(node).backgroundColor;
      if (opaque(c)) { bg = c; break; }
      node = node.parentElement;
    }
    if (!bg) bg = getComputedStyle(document.body).backgroundColor;
    const fg = cs.color, border = cs.borderColor;
    host.remove();
    return { fg, bg, border };
  };
  return {
    pending_accept: probe('tag pending_accept', 'card'),
    cooking: probe('tag cooking', 'card'),
    completed: probe('tag completed', 'card'),
    cancelled: probe('tag cancelled', 'card'),
    pending_pay: probe('tag pending_pay', 'card'),
    primary: probe('primary', 'ops'),
    ghost: probe('ghost', 'ops'),
    danger: probe('danger', 'ops'),
    chip_on: probe('chip on', 'card'),
    chip_soldout: probe('chip soldout', 'card'),
    chip_off: probe('chip off', 'card'),
    input: probe('input', 'field'),
    btn_line: probe('btn-line', ''),
    muted: probe('muted', 'card'),
  };
}
"""


def ratio(pair):
    import re

    def lum(css):
        nums = [float(v) for v in re.findall(r'[\d.]+', css)]

        def f(c):
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        r, g, b = (nums[0] / 255, nums[1] / 255, nums[2] / 255)
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

    l1, l2 = lum(pair['fg']), lum(pair['bg'])
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def main():
    with tempfile.TemporaryDirectory() as data_dir:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=.2)
                    conn.request('GET', '/api/v1/health')
                    conn.getresponse().read()
                    conn.close()
                    break
                except Exception:
                    if server.poll() is not None:
                        raise RuntimeError('Backend stopped before test')
                    time.sleep(.1)
            else:
                raise RuntimeError('Backend did not start')

            orders = [
                dict(orderId='a1', no='NO1', status='pending_accept', table={'name': 'A1'},
                     createdAt='2026-11-04T08:00:00Z', diners=2, amount={'total': 1200, 'itemCount': 1},
                     items=[{'name': '测试菜', 'quantity': 1, 'price': 1200, 'subtotal': 1200}]),
                dict(orderId='c1', no='NO2', status='cooking', table={'name': 'B2'},
                     createdAt='2026-11-04T08:10:00Z', diners=3, amount={'total': 2400, 'itemCount': 2},
                     items=[{'name': '测试菜', 'quantity': 2, 'price': 1200, 'subtotal': 2400}]),
                dict(orderId='d1', no='NO3', status='completed', table={'name': 'C3'},
                     createdAt='2026-11-04T08:20:00Z', diners=1, amount={'total': 800, 'itemCount': 1},
                     items=[{'name': '测试菜', 'quantity': 1, 'price': 800, 'subtotal': 800}]),
                dict(orderId='e1', no='NO4', status='cancelled', table={'name': 'D4'},
                     createdAt='2026-11-04T08:30:00Z', diners=2, amount={'total': 600, 'itemCount': 1},
                     items=[{'name': '测试菜', 'quantity': 1, 'price': 600, 'subtotal': 600}]),
            ]

            saved_store = []

            def api(route):
                req = route.request
                parsed = urlparse(req.url)
                path = parsed.path.removeprefix('/api/v1')
                query = parse_qs(parsed.query)
                if path == '/auth/merchant/login':
                    data = {'accessToken': 't1', 'refreshToken': 'r1', 'expiresIn': 7200,
                            'user': {'role': 'manager', 'displayName': '店长'}}
                elif path == '/auth/merchant/me':
                    data = {'user': {'role': 'manager', 'displayName': '店长'}}
                elif path == '/merchant/store':
                    if req.method == 'PUT':
                        data = req.post_data_json
                        saved_store.append(data)
                    else:
                        data = {'name': '验收门店'}
                elif path == '/merchant/tables':
                    data = {'list': [{'id': 't1', 'name': 'A1', 'status': 'free', 'enabled': True,
                                      'seats': 4, 'openOrderCount': 0, 'tableCode': 'A1'}]}
                elif path == '/merchant/service-calls':
                    data = {'list': [], 'total': 0}
                elif path == '/merchant/orders/summary':
                    data = {'pending_accept': 1, 'pendingTotal': 1, 'cooking': 1, 'completed': 1, 'cancelled': 1}
                elif path == '/merchant/orders/pending-snapshot':
                    data = {'orderIds': [o['orderId'] for o in orders if o['status'] == 'pending_accept']}
                elif path == '/merchant/orders/events':
                    data = {'cursor': 1, 'events': [], 'firstPoll': True}
                elif path == '/merchant/orders':
                    status = query.get('status', [''])[0]
                    rows = orders if status in ('pending_all', '') else [o for o in orders if o['status'] == status]
                    data = {'list': rows, 'total': len(rows), 'page': 1, 'pageSize': 20}
                elif path == '/merchant/dishes':
                    data = {'list': [{'id': 'd1', 'name': '测试菜', 'price': 1200, 'categoryId': 'c1',
                                      'status': 'on', 'monthlySales': 3}]}
                elif path == '/merchant/categories':
                    data = {'list': [{'id': 'c1', 'name': '热菜', 'sort': 0, 'dishCount': 1}]}
                elif path == '/system/addresses':
                    data = {'candidates': ['http://192.168.1.10:8000']}
                elif path.startswith('/merchant/tables/t1/qrcode'):
                    data = {'tableName': 'A1', 'url': 'http://192.168.1.10:8000/t/A1', 'baseUsed': 'auto',
                            'tableCode': 'A1', 'svg': '<svg xmlns="http://www.w3.org/2000/svg"></svg>'}
                elif path.startswith('/merchant/stats'):
                    data = {'summary': {'revenue': 100, 'orderCount': 1, 'avgTicket': 100,
                                        'completedCount': 1, 'cancelledCount': 0}}
                else:
                    data = {}
                route.fulfill(json={'code': 0, 'data': data})

            with sync_playwright() as p:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                context = browser.new_context(service_workers='block', viewport={'width': 375, 'height': 720})
                context.route('**/api/**', api)
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))

                # ---- 登录页：标注、密码掩码、焦点指示、主按钮对比度 ----
                page.goto(base_url(port) + '/m/')
                page.locator('#username').wait_for()
                assert page.locator('label:has-text("账号")').count() == 1
                assert page.locator('label:has-text("密码")').count() == 1
                assert page.locator('#password').evaluate('el => el.type') == 'password'
                login_btn = page.locator('#doLogin')
                assert login_btn.evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(184, 61, 11)'
                pairs = page.evaluate(CONTRAST_JS, {'登录按钮': '#doLogin', '登录标题': '.login h2', '说明文字': '.login p'})
                assert pairs['登录按钮'] >= 4.5, pairs
                assert pairs['登录标题'] >= 4.5, pairs
                page.keyboard.press('Tab')
                outline = page.evaluate("() => { const el = document.activeElement; const cs = getComputedStyle(el);"
                                        " return el.id + '|' + cs.outlineStyle + '|' + cs.outlineColor; }")
                assert 'solid' in outline and '184, 61, 11' in outline, outline

                # ---- 登录进入工作台 ----
                page.locator('#username').fill('manager')
                page.locator('#password').fill('manager123')
                page.locator('#doLogin').click()
                page.locator('#logoutBtn').wait_for(timeout=10000)

                # 设置页保留字段和保存语义，窄屏不横向溢出。
                page.locator('[data-view="settings"]').click()
                page.locator('#storeName').wait_for()
                # 应用版本卡片（#appUpdateCard）没有原生桥时隐藏：共 6 张，可见 5 张
                assert page.locator('.settings-card').count() == 6
                assert page.locator('.settings-card:visible').count() == 5
                assert page.locator('#muteAlerts').get_attribute('aria-pressed') == 'false'
                for width in (320, 375, 768):
                    page.set_viewport_size({'width': width, 'height': 720})
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1')
                page.locator('#storeName').fill('测试门店')
                assert page.locator('#storePay').count() == 0
                assert page.locator('#vmqWxImage, #vmqAliImage').count() == 2
                page.locator('#saveStore').click()
                page.wait_for_function("document.querySelector('#saveStore') && !document.querySelector('#saveStore').disabled")
                assert saved_store and saved_store[-1]['name'] == '测试门店'
                assert 'paymentMode' not in saved_store[-1]
                page.set_viewport_size({'width': 375, 'height': 720})
                page.locator('[data-view="orders"]').click()

                # ---- 设计令牌与导航 ----
                assert page.evaluate("getComputedStyle(document.body).backgroundColor") == 'rgb(247, 245, 242)'
                tabs = page.locator('.tabbar button')
                assert tabs.count() == 6
                for i in range(tabs.count()):
                    box = tabs.nth(i).bounding_box()
                    assert box['height'] >= 44 and box['width'] >= 44, box
                    assert tabs.nth(i).inner_text().strip(), 'tab 必须有文字标签'
                assert page.locator('.tabbar .ic svg').count() == 6, '导航必须使用矢量图标'
                assert page.evaluate("document.querySelector('.tabbar .ic').textContent") == '', '导航图标不得残留 emoji'

                # ---- 触控目标 ≥44px ----
                for sel in ['.seg button', '.ops button', '#pendingPill', '#logoutBtn', '.order-refresh', '.order-details']:
                    nodes = page.locator(sel)
                    for i in range(nodes.count()):
                        box = nodes.nth(i).bounding_box()
                        if box is None:
                            continue
                        assert box['height'] >= 44, (sel, box)
                        if not sel.startswith('#'):
                            assert box['width'] >= 44, (sel, box)

                # ---- 实际渲染对比度（正文 ≥4.5:1） ----
                pairs = page.evaluate(CONTRAST_JS, {
                    '店名': '.topbar h1', '副标题': '.topbar .sub', '订单桌号': '.card-head .table',
                    '时间': '.card-head .when', '菜品行': '.items .row span', '金额': '.amount b',
                    '主操作接单': '.ops .primary', '完成操作': '.ops .dark',
                })
                for name, value in pairs.items():
                    assert value is not None and value >= 4.5, (name, value)

                # ---- 状态标签与控件（探针取真实类名样式，正文 ≥4.5:1；边界 ≥3:1） ----
                probes = page.evaluate(TAG_PROBE_JS)
                for name in ['pending_accept', 'cooking', 'completed', 'cancelled', 'pending_pay',
                             'primary', 'ghost', 'danger', 'chip_on', 'chip_soldout', 'chip_off', 'btn_line', 'muted']:
                    value = ratio(probes[name])
                    assert value >= 4.5, (name, value, probes[name])
                border_probe = probes['input']
                border_value = ratio({'fg': border_probe['border'], 'bg': border_probe['bg']})
                assert border_value >= 3.0, ('input border', border_value, border_probe)

                # ---- 空状态：矢量图标 + 文案（弱化文字对比度） ----
                page.locator('[data-view="calls"]').click()
                page.locator('.empty').wait_for()
                assert page.locator('.empty .ic svg').count() >= 1
                assert page.locator('.empty p').inner_text().strip()
                muted_pair = page.evaluate(CONTRAST_JS, {'备注说明': '.muted'})
                assert muted_pair['备注说明'] is not None and muted_pair['备注说明'] >= 4.5, muted_pair

                # ---- 弹窗：对话框语义、关闭、Esc、焦点归还、返回键优先关面板 ----
                page.locator('[data-view="tables"]').click()
                page.locator('button[data-qr]').first.click()
                sheet = page.locator('.sheet')
                sheet.wait_for()
                assert sheet.get_attribute('role') == 'dialog'
                assert sheet.get_attribute('aria-modal') == 'true'
                assert sheet.get_attribute('aria-labelledby'), '弹窗标题必须关联'
                assert page.locator('.sheet [data-sheet-close]').count() == 1
                page.keyboard.press('Escape')
                page.wait_for_timeout(400)
                assert page.locator('.sheet.show').count() == 0
                assert page.evaluate("document.activeElement && document.activeElement.tagName") != 'BODY', \
                    '关闭后焦点须回到触发控件'
                page.locator('button[data-qr]').first.click()
                sheet.wait_for()
                page.go_back()
                page.wait_for_timeout(400)
                assert page.locator('.sheet.show').count() == 0

                # ---- 断点：320px 无横向溢出；1024px 内容限宽居中 ----
                page.set_viewport_size({'width': 320, 'height': 640})
                page.wait_for_timeout(200)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), '320px 不得横向溢出'
                for i in range(page.locator('.tabbar button').count()):
                    box = page.locator('.tabbar button').nth(i).bounding_box()
                    assert box['width'] >= 44, box
                page.set_viewport_size({'width': 1024, 'height': 800})
                page.wait_for_timeout(200)
                assert page.evaluate("getComputedStyle(document.querySelector('.page')).maxWidth") == '768px'
                page_box = page.locator('.page').bounding_box()
                assert page_box['width'] <= 768.5, page_box

                # ---- 减少动态效果 ----
                page.emulate_media(reduced_motion='reduce')
                duration = page.evaluate("() => { const el = document.querySelector('#logoutBtn');"
                                         " return getComputedStyle(el).transitionDuration; }")
                assert duration and duration != '0s' and float(duration.rstrip('s').split(',')[0]) <= 0.001, duration

                assert not errors, errors
                browser.close()
            print('PASS: F-M009 design tokens, contrast, touch targets, dialog a11y and breakpoints')
        finally:
            server.terminate()
            server.wait(timeout=10)


def base_url(port):
    return 'http://127.0.0.1:' + str(port)


if __name__ == '__main__':
    main()

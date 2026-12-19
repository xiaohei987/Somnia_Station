"""Browser interaction test against a live app and a controlled Vmq response."""
import json
import os
import re
import sqlite3
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def fetch_local(url, timeout=5):
    """限定本测试的请求目标为 http(s) + 本机回环地址（同 smoke_test 约定）。"""
    parts = urllib.parse.urlsplit(url)
    assert parts.scheme in ('http', 'https') and parts.hostname in ('127.0.0.1', 'localhost'), url
    return urllib.request.urlopen(url, timeout=timeout)


def main():
    worker = (ROOT / 'static' / 'sw.js').read_text(encoding='utf-8')
    script_version = re.search(r'app\.js\?v=(\d+)', worker).group(1)
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env['SOMNIA_DATA_DIR'] = directory
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = 'http://127.0.0.1:%d' % port
        # 本测试只访问本机临时端口的回环地址；显式限定协议与目标主机（同 smoke_test 约定）
        assert base.startswith('http://127.0.0.1:')
        try:
            for _ in range(100):
                try:
                    fetch_local(base + '/api/v1/health', timeout=.2).close()
                    break
                except Exception:
                    if server.poll() is not None:
                        raise RuntimeError('backend stopped')
                    time.sleep(.1)
            else:
                raise RuntimeError('backend did not start')
            # The local emulator's versioned entry keeps the same origin and bypasses a stale /m/ document.
            with fetch_local(base + '/_workbench_v19/m/') as entry:
                assert entry.headers['Cache-Control'] == 'no-cache, must-revalidate'
                assert ('/static/merchant/app.js?v=' + script_version).encode() in entry.read()
            with sync_playwright() as p:
                edge = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
                browser_path = os.environ.get('SOMNIA_TEST_BROWSER') or (str(edge) if edge.exists() else None)
                browser = p.chromium.launch(headless=True, **({'executable_path': browser_path} if browser_path else {}))
                context = browser.new_context(service_workers='block', viewport={'width': 390, 'height': 844})
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', lambda dialog: dialog.accept())
                paid = {'value': False}
                confirm_bodies = []
                vmq = {'online': True, 'failure': False}
                call_state = {'imageOk': True}
                call = {'id': 'call1', 'kind': 'bill', 'status': 'pending', 'checkoutRequired': True, 'table': {'name': '3号桌'}, 'createdAt': '2026-11-05T10:00:00Z'}
                item = {'id': 'co1', 'callId': 'call1', 'tableName': '3号桌', 'channel': 1, 'totalCents': 2000, 'state': 'waiting', 'manualAmount': True, 'orders': [{'orderNo': 'o001', 'totalCents': 2000, 'items': [{'name': '测试菜', 'quantity': 1}]}]}
                def mock(route):
                    url = route.request.url
                    if url.endswith('/vmq/state'):
                        if vmq['failure']:
                            route.abort('failed')
                            return
                        data = {'online': vmq['online'], 'message': '收款线索待人工核对' if not vmq['online'] else '监听在线'}
                    elif '/service-calls?' in url:
                        data = {'list': [] if paid['value'] else [call]}
                    elif '/service-calls/call1/checkout' in url and route.request.method == 'GET':
                        data = {'checkout': None, 'channels': [1], 'totalCents': 2000, 'orders': [{'no': 'o001', 'amount': {'total': 2000}, 'items': [{'name': '测试菜', 'quantity': 1}]}]}
                    elif '/service-calls/call1/checkout' in url:
                        data = dict(item)
                    elif url.endswith('/checkouts/co1/code-image'):
                        # 变更 014：呼叫入口等待态同样优先展示商家留存收款码图片
                        if call_state['imageOk'] == 'broken':
                            data = {'image': 'iVBORw0KGgo=', 'mime': 'image/png'}
                        elif call_state['imageOk']:
                            data = {'image': 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'mime': 'image/png'}
                        else:
                            route.fulfill(status=404, content_type='application/json',
                                          body=json.dumps({'code': 3002, 'message': '留存收款码图片不可用', 'data': None}))
                            return
                    elif url.endswith('/checkouts/co1/qr'):
                        data = {'svg': '<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>'}
                    elif url.endswith('/checkouts/co1/confirm'):
                        confirm_bodies.append(route.request.post_data_json)
                        data = dict(item, state='paid', paidAt='2026-11-05T10:05:00Z', confirmationSource='manual')
                    elif url.endswith('/checkouts/co1'):
                        data = dict(item, state='paid' if paid['value'] else 'waiting')
                    else:
                        route.continue_()
                        return
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'message': 'ok', 'data': data}))
                # backend-0003：路由 mock 需先于登录注册——登录后的首轮对账即会自动弹出
                # 待处理结账呼叫的结算抽屉（预览态，不自动创建支付单），依赖 mock 数据。
                context.route('**/api/v1/merchant/**', mock)
                page.goto(base + '/m/')
                page.locator('#username').fill('manager')
                page.locator('#password').fill('manager123')
                page.locator('#doLogin').click()
                page.locator('#logoutBtn').wait_for()
                page.get_by_text('该桌待结订单：1 笔').wait_for(timeout=10000)
                page.locator('[data-sheet-close]').first.click()
                page.locator('[data-view=calls]').click()
                page.locator('#vmqIndicator.vmq-offline').wait_for()
                assert page.locator('#vmqIndicator').is_disabled()
                assert page.locator('.page-heading #vmqIndicator .vmq-dot').count() == 1
                page.set_viewport_size({'width': 320, 'height': 700})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert page.locator('.call-card .call-icon').count() == 1
                page.set_viewport_size({'width': 390, 'height': 844})
                page.locator('#refreshCalls').click()
                page.locator('#vmqIndicator.vmq-offline').wait_for()
                page.locator('[data-checkout-call=call1]').click()
                page.get_by_text('测试菜 × 1').wait_for()
                page.get_by_role('button', name='发起收款').click()
                page.get_by_text('等待付款确认').wait_for()
                page.get_by_text('请提醒顾客准确输入 ¥20.00，金额必须一致。').wait_for()
                # 变更 014：呼叫入口等待态同样优先展示商家留存收款码图片
                page.locator('#checkoutQr img.qr-image').wait_for()
                # 留存图片不可用时回退展示结算单收款码（Vmq 渲染的 SVG）
                assert page.locator('#checkoutQr img').evaluate('img => img.naturalWidth') == 1
                call_state['imageOk'] = 'broken'
                page.get_by_role('button', name='刷新状态').click()
                page.locator('#checkoutQr svg').wait_for()
                call_state['imageOk'] = False
                page.get_by_role('button', name='刷新状态').click()
                page.locator('#checkoutQr svg').wait_for()
                # 变更 013：到账确认一键化——商家核实实际到账后点「确认到账」，
                # 无需填写原因，请求携带固定默认原因。
                page.get_by_role('button', name='确认到账').click()
                page.get_by_text('结算成功').wait_for()
                assert confirm_bodies == [{'reason': '商家手动核对到账'}]
                manager_context = browser.new_context(service_workers='block', viewport={'width': 390, 'height': 844})
                manager = manager_context.new_page()
                manager.on('pageerror', lambda error: errors.append(str(error)))
                manager.goto(base + '/m/')
                manager.locator('#username').fill('manager')
                manager.locator('#password').fill('manager123')
                manager.locator('#doLogin').click()
                manager.locator('#logoutBtn').wait_for()
                settings = {'wechatVerified': False, 'alipayVerified': False, 'reconciliationRequired': False}
                received = {}
                save_result = {'failure': False, 'network': False}
                busy_states = []
                def manager_mock(route):
                    url = route.request.url
                    if url.endswith('/payment-codes') and route.request.method == 'GET':
                        data = settings
                    elif url.endswith('/payment-codes'):
                        busy_states.append(manager.locator('#savePayment').is_disabled())
                        if save_result['network']:
                            route.abort('failed')
                            return
                        if save_result['failure']:
                            route.fulfill(status=409, content_type='application/json', body=json.dumps({'code': 1006, 'message': '监听离线，请检查监听后重试', 'data': None}))
                            return
                        received.update(route.request.post_data_json)
                        settings.update(wechatVerified=settings['wechatVerified'] or bool(received.get('wechatImage')),
                                        alipayVerified=settings['alipayVerified'] or bool(received.get('alipayImage')))
                        data = {'paymentMode': 'vmq'}
                    else:
                        route.continue_()
                        return
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'message': 'ok', 'data': data}))
                manager_context.route('**/api/v1/merchant/**', manager_mock)
                manager.locator('[data-view=settings]').click()
                manager.get_by_text('（未验证）').first.wait_for()
                assert manager.locator('#storePay, #vmqBase, #vmqSecret').count() == 0
                manager.locator('#vmqWxImage').set_input_files({'name': 'wx.png', 'mimeType': 'image/png', 'buffer': b'wx-qr'})
                manager.locator('#savePayment').click()
                manager.get_by_text('保存成功，桌台结算已启用。').wait_for()
                assert received == {'wechatImage': 'd3gtcXI=', 'alipayImage': ''}
                assert manager.get_by_text('（已配置）').count() == 1
                assert manager.get_by_text('（未验证）').count() == 1
                manager.locator('#vmqWxImage').set_input_files({'name': 'wx.png', 'mimeType': 'image/png', 'buffer': b'wx-qr'})
                manager.locator('#vmqAliImage').set_input_files({'name': 'ali.png', 'mimeType': 'image/png', 'buffer': b'ali-qr'})
                manager.locator('#savePayment').click()
                manager.get_by_text('保存成功，桌台结算已启用。').wait_for()
                assert received == {'wechatImage': 'd3gtcXI=', 'alipayImage': 'YWxpLXFy'} and all(busy_states)
                assert manager.get_by_text('（已配置）').count() == 2
                save_result['failure'] = True
                manager.locator('#savePayment').click()
                manager.get_by_text('监听离线，请检查监听后重试').wait_for()
                assert not manager.locator('#savePayment').is_disabled()
                save_result.update(failure=False, network=True)
                manager.locator('#savePayment').click()
                manager.get_by_text('保存结果未知，请刷新状态并联系部署人员核对。').wait_for()
                manager.locator('[data-view=calls]').click()
                assert manager.locator('#callRecords, #callIncidents').count() == 0
                assert page.locator('#callRecords, #callIncidents').count() == 0
                # ---- F-M014：桌台页结算入口——首位按钮、空闲置灰、抽屉预览与静态码回退（变更 013：操作只留确认到账与刷新） ----
                settle_context = browser.new_context(service_workers='block', viewport={'width': 390, 'height': 844})
                settle_page = settle_context.new_page()
                settle_page.on('pageerror', lambda error: errors.append(str(error)))
                settle_page.on('dialog', lambda dialog: dialog.accept())
                settle_page.goto(base + '/m/')
                settle_page.locator('#username').fill('manager')
                settle_page.locator('#password').fill('manager123')
                settle_page.locator('#doLogin').click()
                settle_page.locator('#logoutBtn').wait_for()
                settle_headers = {'Authorization': 'Bearer ' + settle_page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")}
                settle_tables = settle_context.request.get(base + '/api/v1/merchant/tables', headers=settle_headers).json()['data']['list']
                target = next(t for t in settle_tables if t['tableCode'] == 't-a1b2c3')
                idle_table = next(t for t in settle_tables if t['tableCode'] == 't-d4e5f6')
                settle_session = settle_context.request.post(base + '/api/v1/sessions', data={'tableCode': target['tableCode']}).json()['data']
                conn = sqlite3.connect(Path(directory) / 'somnia.db')
                try:
                    conn.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
                    conn.commit()
                finally:
                    conn.close()
                settle_order = settle_context.request.post(
                    base + '/api/v1/orders',
                    headers={'Authorization': 'Bearer ' + settle_session['tableToken']},
                    data={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]}).json()['data']
                assert settle_order['amount']['total'] == 500
                for action in ('accept', 'complete'):
                    response = settle_context.request.post(
                        base + '/api/v1/merchant/orders/' + settle_order['orderId'] + '/' + action,
                        headers=settle_headers)
                    assert response.ok, response.text()
                settle_page.locator('[data-view=tables]').click()
                settle_page.wait_for_function("Array.from(document.querySelectorAll('.table-card')).some(x => x.innerText.includes('3号桌') && x.innerText.includes('1 人'))")
                dining_card = settle_page.locator('.table-card').filter(has_text='3号桌')
                idle_card = settle_page.locator('.table-card').filter(has_text='4号桌')
                # 操作区首位必须是「结算」且位于「二维码」之前；就餐中且有活跃会话可点，空闲桌置灰
                assert dining_card.locator('.acts button').first.get_attribute('data-settle') == target['id']
                assert dining_card.locator('.acts button[data-settle]').evaluate('el => el.nextElementSibling && el.nextElementSibling.textContent') == '二维码'
                assert not dining_card.locator('.acts button[data-settle]').is_disabled()
                assert idle_card.locator('.acts button[data-settle]').is_disabled()
                # 真实接单、出餐、桌态和预览。仅模拟已核验渠道与后续支付网关。
                dining_card.locator('[data-settle]').click()
                settle_page.get_by_text('该桌待结订单：1 笔').wait_for()
                settle_page.get_by_text('应收合计 ¥5.00').wait_for()
                settle_page.get_by_text('尚无可用收款渠道', exact=False).wait_for()
                settle_page.locator('[data-sheet-close]').first.click()
                settle_waiting = {'id': 'co-t1', 'callId': '', 'tableName': '3号桌', 'channel': 1, 'totalCents': 500,
                                  'state': 'waiting', 'manualAmount': True,
                                  'orders': [{'orderNo': settle_order['no'], 'totalCents': 500,
                                              'items': [{'name': '香菜牛肉', 'specs_json': '["不辣"]', 'quantity': 1}]}]}
                settle_alipay = dict(settle_waiting, id='co-t2', channel=2)
                settle_state = {'imageOk': True, 'paid': False,
                                'codes': {'wechatVerified': True, 'alipayVerified': True, 'reconciliationRequired': False}}
                settle_svg = '<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>'
                def settle_mock(route):
                    url = route.request.url
                    if url.endswith('/checkouts/co-t1/code-image') or url.endswith('/checkouts/co-t2/code-image'):
                        if settle_state['imageOk']:
                            route.fulfill(status=200, content_type='application/json',
                                          body=json.dumps({'code': 0, 'message': 'ok', 'data': {'image': 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'mime': 'image/png'}}))
                        else:
                            route.fulfill(status=404, content_type='application/json',
                                          body=json.dumps({'code': 3002, 'message': '留存收款码图片不可用', 'data': None}))
                        return
                    if '/tables/' + target['id'] + '/checkout' in url and route.request.method == 'GET':
                        data = route.fetch().json()['data']
                        assert data['orders'][0]['status'] == 'completed'
                        data['channels'] = [1, 2]
                    elif '/tables/' + target['id'] + '/checkout' in url:
                        data = settle_waiting if route.request.post_data_json.get('channel') == 1 else settle_alipay
                    elif url.endswith('/checkouts/co-t1/qr') or url.endswith('/checkouts/co-t2/qr'):
                        data = {'svg': settle_svg}
                    elif url.endswith('/checkouts/co-t1'):
                        data = dict(settle_waiting, state='paid', paidAt='2026-11-10T00:00:00Z', confirmationSource='automatic') if settle_state['paid'] else settle_waiting
                    elif url.endswith('/checkouts/co-t2'):
                        data = dict(settle_alipay, state='paid', paidAt='2026-11-10T00:00:00Z', confirmationSource='automatic') if settle_state['paid'] else settle_alipay
                    elif url.endswith('/payment-codes'):
                        data = settle_state['codes']
                    else:
                        route.continue_()
                        return
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'message': 'ok', 'data': data}))
                settle_context.route('**/api/v1/merchant/**', settle_mock)
                dining_card.locator('[data-settle]').click()
                settle_page.get_by_text('该桌待结订单：1 笔').wait_for()
                settle_page.get_by_text('香菜牛肉（不辣） × 1').wait_for()
                settle_page.get_by_text('应收合计 ¥5.00').wait_for()
                settle_page.get_by_role('button', name='发起收款').click()
                settle_page.get_by_text('等待付款确认').wait_for()
                settle_page.get_by_text('请提醒顾客准确输入 ¥5.00，金额必须一致。').wait_for()
                settle_page.locator('#checkoutQr img.qr-image').wait_for()
                # 留存图片不可用时回退展示结算单收款码（Vmq 渲染的 SVG）
                settle_state['imageOk'] = False
                settle_page.get_by_role('button', name='刷新状态').click()
                settle_page.locator('#checkoutQr svg').wait_for()
                # 服务端确认到账写入 checkout.paid 事件：响铃振动提醒，已打开的抽屉立即刷新为成功态
                settle_state['paid'] = True
                # 直接向事件通道写入 checkout.paid，验证商家端经现有游标轮询消费（关闭结算页后仍能收到提醒）
                conn = sqlite3.connect(Path(directory) / 'somnia.db')
                try:
                    # 模拟到账事务的持久化结果，抽屉收到事件后应立即重读桌态。
                    conn.execute("UPDATE orders SET paid_at=CURRENT_TIMESTAMP,customer_cleared_at=CURRENT_TIMESTAMP WHERE id=?",
                                 (settle_order['orderId'],))
                    conn.execute("UPDATE dining_tables SET status='free',current_diners=NULL WHERE id=?", (target['id'],))
                    conn.execute('INSERT INTO events (store_id,type,order_id,payload_json,created_at) VALUES (?,?,?,?,?)',
                                 ('s01', 'checkout.paid', '', json.dumps({'checkoutId': 'co-t1', 'tableId': target['id'],
                                                                          'tableName': '3号桌', 'totalCents': 500,
                                                                          'channel': 1, 'source': 'automatic'}),
                                  '2026-11-10T00:00:00Z'))
                    conn.commit()
                finally:
                    conn.close()
                settle_page.get_by_text('结算到账 ¥5.00').wait_for(timeout=15000)
                settle_page.get_by_text('结算成功').wait_for()
                dining_card.locator('.table-status.free').wait_for()
                assert dining_card.locator('[data-settle]').is_disabled()
                assert '未完结 0 单' in dining_card.inner_text()
                settle_context.close()
                # ---- backend-0003：呼叫结算事件自动弹出结算抽屉，空单时渲染结构化原因提示 ----
                auto_context = browser.new_context(service_workers='block', viewport={'width': 390, 'height': 844})
                auto_page = auto_context.new_page()
                auto_page.on('pageerror', lambda error: errors.append(str(error)))
                auto_page.goto(base + '/m/')
                auto_page.locator('#username').fill('manager')
                auto_page.locator('#password').fill('manager123')
                auto_page.locator('#doLogin').click()
                auto_page.locator('#logoutBtn').wait_for()
                auto_hints = ['有 1 笔历史订单未归属桌台结算收款模式（门店启用桌台结算前所下），暂不能合并收款',
                              '另有 2 笔打包自取订单不参与桌台结算，请在订单页处理']
                def auto_mock(route):
                    url = route.request.url
                    if '/service-calls/call9/checkout' in url and route.request.method == 'GET':
                        data = {'checkout': None, 'channels': [1], 'totalCents': 0, 'orders': [], 'hints': auto_hints}
                    else:
                        route.continue_()
                        return
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'message': 'ok', 'data': data}))
                auto_context.route('**/api/v1/merchant/**', auto_mock)
                conn = sqlite3.connect(Path(directory) / 'somnia.db')
                try:
                    conn.execute('INSERT INTO events (store_id,type,order_id,payload_json,created_at) VALUES (?,?,?,?,?)',
                                 ('s01', 'service_call.created', '', json.dumps({'callId': 'call9', 'tableId': 'tb-x',
                                                                                 'kind': 'bill', 'checkoutRequired': True}),
                                  '2026-11-10T00:01:00Z'))
                    conn.commit()
                finally:
                    conn.close()
                auto_page.get_by_text('另有 2 笔打包自取订单不参与桌台结算，请在订单页处理').wait_for(timeout=15000)
                auto_page.get_by_text(auto_hints[0]).wait_for()
                # 空单预览不提供「发起收款」，避免对零金额创建支付单
                assert auto_page.get_by_role('button', name='发起收款').count() == 0
                auto_context.close()
                # 待核对态隐藏二维码，验证商家核实未付后关闭旧单和刷新远端关闭状态。
                review_context = browser.new_context(service_workers='block', viewport={'width': 390, 'height': 844})
                review_page = review_context.new_page()
                review_page.on('pageerror', lambda error: errors.append(str(error)))
                review_state = {'closed': False}
                review_item = {'id': 'co-r1', 'callId': 'call1', 'tableName': '3号桌', 'channel': 1, 'totalCents': 2000,
                               'state': 'review', 'externalOrderId': 'remote-1', 'externalClosedAt': None,
                               'orders': [{'orderNo': 'o001', 'totalCents': 2000, 'items': [{'name': '测试菜', 'quantity': 1}]}]}
                def review_mock(route):
                    url = route.request.url
                    if '/service-calls?' in url:
                        data = {'list': [call]}
                    elif '/service-calls/call1/checkout' in url and route.request.method == 'GET':
                        data = {'checkout': None, 'channels': [1], 'orders': [], 'hints': ['旧支付单已关闭，可重新结算']} if review_state['closed'] else {'checkout': review_item}
                    elif url.endswith('/checkouts/co-r1/close'):
                        review_state['closed'] = True
                        data = dict(review_item, externalClosedAt='2026-11-14T00:00:00Z')
                    elif url.endswith('/checkouts/co-r1'):
                        data = dict(review_item, externalClosedAt='2026-11-14T00:00:00Z' if review_state['closed'] else None)
                    else:
                        route.continue_()
                        return
                    route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'message': 'ok', 'data': data}))
                review_context.route('**/api/v1/merchant/**', review_mock)
                review_page.goto(base + '/m/')
                review_page.locator('#username').fill('manager')
                review_page.locator('#password').fill('manager123')
                review_page.locator('#doLogin').click()
                review_page.locator('#logoutBtn').wait_for()
                # 登录后待处理结账呼叫自动弹出抽屉，直接呈现超时待核对态
                review_page.get_by_text('收款支付单已超时').wait_for(timeout=10000)
                assert review_page.locator('#checkoutQr').count() == 0
                assert review_page.get_by_role('button', name='确认到账').count() == 1
                assert review_page.get_by_role('button', name='刷新状态').count() == 1
                assert review_page.get_by_role('button', name='重新发起收款').count() == 0
                # 刷新状态自动核对远端支付单：已关闭则解锁并提示重新点「结算」发起收款
                review_page.once('dialog', lambda dialog: dialog.accept())
                review_page.locator('#checkoutCloseRemote').click()
                review_page.get_by_text('旧支付单已关闭，可重新结算').wait_for()
                review_state['closed'] = False
                review_page.locator('[data-sheet-close]').first.click()
                review_page.locator('[data-view=calls]').click()
                review_page.locator('[data-checkout-call=call1]').click()
                review_page.locator('#checkoutCloseRemote').wait_for()
                review_state['closed'] = True
                review_page.get_by_role('button', name='刷新状态').click()
                review_page.get_by_text('原支付单已关闭').wait_for()
                review_context.close()
                # Old service-worker entries must not replace the versioned merchant script.
                cached_context = browser.new_context(service_workers='allow')
                cached_page = cached_context.new_page()
                cached_page.goto(base + '/m/')
                cached_page.evaluate("navigator.serviceWorker.ready")
                cached_page.evaluate("""async () => {
                    const c = await caches.open('old-workbench');
                    await c.put('/static/merchant/app.js', new Response('document.body.textContent = "STALE APP";', {headers: {'Content-Type': 'application/javascript'}}));
                }""")
                cached_page.reload()
                cached_page.locator('#username').wait_for()
                assert 'STALE APP' not in cached_page.locator('body').inner_text()
                assert '?v=' + script_version in cached_page.locator('script[src*="merchant/app.js"]').get_attribute('src')
                cached_context.close()
                assert not errors, errors
                browser.close()
                print('PASS: merchant checkout, simplified payment configuration and record permissions')
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == '__main__':
    main()

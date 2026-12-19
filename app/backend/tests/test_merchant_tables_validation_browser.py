"""Merchant table toasts, form validation, QR rotation and release/delete flows."""
# 对应测试文档 001：T-1、T-2、T-3、T-6、T-7、T-8、T-9、O-10、O-11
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
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = os.environ.copy(); env['SOMNIA_DATA_DIR'] = data_dir
        server = subprocess.Popen([sys.executable, 'run.py', '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                context = browser.new_context(service_workers='block')
                page = context.new_page(); errors = []
                dialog_log = []; dialog_actions = []  # 弹窗文案依序记录；动作队列缺省 accept，取消用例提前塞 dismiss
                def handle_dialog(dialog):
                    dialog_log.append(dialog.message)
                    action = dialog_actions.pop(0) if dialog_actions else 'accept'
                    if action == 'dismiss': dialog.dismiss()
                    else: dialog.accept()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', handle_dialog)
                page.goto(base + '/m/')
                page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=tables]').click(); page.locator('.table-card').first.wait_for()
                token = page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                headers = {'Authorization': 'Bearer ' + token}
                def table_api():
                    return context.request.get(base + '/api/v1/merchant/tables', headers=headers).json()['data']['list']
                def table_by(table_id):
                    return next(item for item in table_api() if item['id'] == table_id)
                def overview_total():
                    text = page.evaluate("document.querySelector('.table-summary div:nth-child(3)').innerText")
                    return int(''.join(ch for ch in text if ch.isdigit()))
                def card_of(name):
                    return page.locator('.table-card').filter(has_text=name)
                def card_state(name, state_text, timeout=15000):
                    page.wait_for_function("([name, text]) => Array.from(document.querySelectorAll('.table-card'))"
                                           ".some(x => x.innerText.includes(name) && x.innerText.includes(text))",
                                           arg=[name, state_text], timeout=timeout)
                def close_sheet():
                    page.locator('.sheet.show [data-sheet-close]').click(); page.locator('.sheet').wait_for(state='detached')
                def sheet_gone():
                    page.locator('.sheet').wait_for(state='detached')
                baseline = len(table_api())

                # ---- T-1：新增桌台 toast、卡片字样、总桌台 +1 ----
                page.locator('#addTableBtn').click()
                page.locator('.sheet.show #tableName').fill('测试-桌A'); page.locator('.sheet.show #tableSeats').fill('4')
                page.locator('.sheet.show #saveTable').click(); page.get_by_text('桌台已创建').wait_for()
                sheet_gone()
                card = card_of('测试-桌A'); card.wait_for()
                card_text = card.inner_text()
                assert '空闲' in card_text and '座位数 4' in card_text and '未完结 0 单' in card_text
                assert overview_total() == baseline + 1
                table_id = next(t for t in table_api() if t['name'] == '测试-桌A')['id']

                # ---- T-2：编辑保存、重名不创建、桌号留空 ----
                card.locator('[data-edit-table]').click()
                page.locator('.sheet.show #tableName').fill('测试-桌B'); page.locator('.sheet.show #tableSeats').fill('6')
                page.locator('.sheet.show #saveTable').click(); page.get_by_text('桌台已保存').wait_for()
                sheet_gone()
                card = card_of('测试-桌B'); card.wait_for()
                assert '座位数 6' in card.inner_text()
                page.locator('#addTableBtn').click()
                page.locator('.sheet.show #tableName').fill('测试-桌B'); page.locator('.sheet.show #tableSeats').fill('4')
                page.locator('.sheet.show #saveTable').click()
                page.get_by_text('桌号「测试-桌B」已存在').wait_for()
                assert len([t for t in table_api() if t['name'] == '测试-桌B']) == 1
                assert card_of('测试-桌B').count() == 1
                page.locator('.sheet.show #tableName').fill('')
                page.locator('.sheet.show #saveTable').click(); page.get_by_text('桌号须为 1 至 30 个字').wait_for()
                close_sheet()

                # ---- T-3：二维码面板标题与三个按钮文案（本机地址警告在 127.0.0.1 下必然出现） ----
                card.locator('[data-qr]').click()
                title = page.locator('.sheet.show h3'); title.wait_for()
                assert title.inner_text() == '测试-桌B · 桌台码'
                assert page.locator('.sheet.show #regenerateQr').inner_text() == '更换桌台码'
                assert page.locator('.sheet.show #savePng').inner_text() == '下载二维码 PNG（可打印 / 存相册）'
                assert page.locator('.sheet.show #openUrl').inner_text() == '在新窗口打开点餐页'

                # ---- T-6：换码强确认，取消码不变，确定后换新码 ----
                qr_endpoint = base + '/api/v1/merchant/tables/' + table_id + '/qrcode'
                old_code = context.request.get(qr_endpoint, headers=headers).json()['data']['tableCode']
                dialog_actions.append('dismiss')
                page.locator('.sheet.show #regenerateQr').click()
                assert dialog_log[-1] == '更换后旧二维码立即失效，已打印的二维码也不能再使用。确认更换？'
                assert context.request.get(qr_endpoint, headers=headers).json()['data']['tableCode'] == old_code
                page.locator('.sheet.show #regenerateQr').click()
                assert dialog_log[-1] == '更换后旧二维码立即失效，已打印的二维码也不能再使用。确认更换？'
                page.get_by_text('桌台码已更换，请保存并重新打印').wait_for()
                new_code = context.request.get(qr_endpoint, headers=headers).json()['data']['tableCode']
                assert new_code != old_code
                close_sheet()

                # ---- T-7：停用强确认（取消不变 / 确定停用 / 重新启用恢复空闲） ----
                card.locator('[data-edit-table]').click()
                page.locator('.sheet.show #tableEnabled').uncheck()
                dialog_actions.append('dismiss')
                page.locator('.sheet.show #saveTable').click()
                assert dialog_log[-1] == '停用桌台后顾客将不能下单。当前有 0 个未完结订单，确认停用？'
                assert table_by(table_id)['enabled'] is True
                page.locator('.sheet.show #saveTable').click()
                assert dialog_log[-1] == '停用桌台后顾客将不能下单。当前有 0 个未完结订单，确认停用？'
                page.get_by_text('桌台已保存').wait_for()
                card_state('测试-桌B', '已停用')
                sheet_gone()
                card.locator('[data-edit-table]').click()
                page.locator('.sheet.show #tableEnabled').check()
                no_confirm = len(dialog_log)
                page.locator('.sheet.show #saveTable').click(); page.get_by_text('桌台已保存').wait_for()
                assert len(dialog_log) == no_confirm  # 启用无二次确认
                card_state('测试-桌B', '空闲')
                sheet_gone()

                # ---- T-8：座位数 0 / 51 / 4.5 拒绝，1 / 50 保存成功 ----
                page.locator('#addTableBtn').click()
                page.locator('.sheet.show #tableName').fill('边界桌A')
                for seats in ('0', '51', '4.5'):
                    page.locator('.sheet.show #tableSeats').fill(seats)
                    page.locator('.sheet.show #saveTable').click()
                    page.get_by_text('座位数须为 1 至 50 的整数').wait_for()
                page.locator('.sheet.show #tableSeats').fill('1'); page.locator('.sheet.show #saveTable').click()
                page.get_by_text('桌台已创建').wait_for()
                card_of('边界桌A').wait_for()
                sheet_gone()
                page.locator('#addTableBtn').click()
                page.locator('.sheet.show #tableName').fill('边界桌B'); page.locator('.sheet.show #tableSeats').fill('50')
                page.locator('.sheet.show #saveTable').click(); page.get_by_text('桌台已创建').wait_for()
                card_of('边界桌B').wait_for()
                sheet_gone()
                # 边界桌不参与后续用例，删掉让总桌台数回到基线口径
                for item in table_api():
                    if item['name'] in ('边界桌A', '边界桌B'):
                        assert context.request.delete(base + '/api/v1/merchant/tables/' + item['id'], headers=headers).ok
                page.locator('[data-view=orders]').click(); page.locator('[data-view=tables]').click()
                card_of('测试-桌B').wait_for()
                assert overview_total() == baseline + 1

                # ---- T-9：删除有未完结订单的就餐中桌台，历史订单保留桌名快照 ----
                order_table = context.request.post(base + '/api/v1/merchant/tables', headers=headers,
                                                   data={'name': '订单桌', 'seats': 4}).json()['data']
                session = context.request.post(base + '/api/v1/sessions', data={'tableCode': order_table['tableCode']}).json()['data']
                customer_headers = {'Authorization': 'Bearer ' + session['tableToken']}
                menu = context.request.get(base + '/api/v1/menu', headers=customer_headers).json()['data']
                dish = next(d for category in menu['categories'] for d in category['dishes'] if d['status'] == 'on')
                sku = (dish.get('skus') or [{'price': dish['price']}])[0]
                def place_order(session_token):
                    body = {'items': [{'dishId': dish['id'], 'skuId': sku.get('skuId', ''), 'quantity': 1,
                                       'confirmedPrice': sku['price']}], 'diners': 2}
                    result = context.request.post(base + '/api/v1/orders', headers={'Authorization': 'Bearer ' + session_token},
                                                  data=body).json()
                    assert result['code'] == 0, result
                    return result['data']
                def orders_api():
                    return context.request.get(base + '/api/v1/merchant/orders', headers=headers).json()['data']['list']
                paid_order = place_order(session['tableToken'])
                assert context.request.post(base + '/api/v1/merchant/orders/' + paid_order['orderId'] + '/accept', headers=headers).ok
                assert context.request.post(base + '/api/v1/merchant/orders/' + paid_order['orderId'] + '/complete', headers=headers).ok
                # 到店付在接单时记账，已收款且出餐后空闲。下一单重新占桌。
                assert table_by(order_table['id'])['status'] == 'free'
                card_state('订单桌', '空闲')
                card_state('订单桌', '未完结 0 单')
                open_order = place_order(session['tableToken'])
                card_state('订单桌', '未完结 1 单')
                card_o = card_of('订单桌')
                assert '就餐中' in card_o.inner_text()
                card_o.locator('[data-del-table]').click()
                assert dialog_log[-1] == '删除后不可恢复，顾客扫码将提示桌台码无效，历史订单仍会保留。当前有 1 个未完结订单。确认删除「订单桌」？'
                page.get_by_text('桌台已删除').wait_for()
                card_o.wait_for(state='detached')
                snapshot = next(o for o in orders_api() if o['orderId'] == paid_order['orderId'])
                assert (snapshot.get('table') or {}).get('name') == '订单桌'

                # ---- O-10：释放桌台强确认；未完结单自动取消，已完成单不受影响 ----
                code_b = table_by(table_id)['tableCode']
                session_b = context.request.post(base + '/api/v1/sessions', data={'tableCode': code_b}).json()['data']
                done_order = place_order(session_b['tableToken'])
                assert context.request.post(base + '/api/v1/merchant/orders/' + done_order['orderId'] + '/accept', headers=headers).ok
                assert context.request.post(base + '/api/v1/merchant/orders/' + done_order['orderId'] + '/complete', headers=headers).ok
                # 到店付在接单时记账，已收款且出餐后空闲。下一单重新占桌。
                assert table_by(table_id)['status'] == 'free'
                card_state('测试-桌B', '空闲')
                pending_order = place_order(session_b['tableToken'])
                card_state('测试-桌B', '未完结 1 单')
                card = card_of('测试-桌B')
                dialog_actions.append('dismiss')
                card.locator('[data-release]').click()
                assert dialog_log[-1] == '确认释放「测试-桌B」？当前有 1 个未完结订单。'
                assert table_by(table_id)['status'] == 'dining'
                assert next(o for o in orders_api() if o['orderId'] == pending_order['orderId'])['status'] == 'pending_accept'
                card.locator('[data-release]').click()
                assert dialog_log[-1] == '确认释放「测试-桌B」？当前有 1 个未完结订单。'
                page.get_by_text('桌台已释放').wait_for()
                card_state('测试-桌B', '空闲'); card_state('测试-桌B', '未完结 0 单')
                statuses = {o['orderId']: o['status'] for o in orders_api()}
                assert statuses[pending_order['orderId']] == 'cancelled'
                assert statuses[done_order['orderId']] == 'completed'

                # ---- O-11：删除桌台确认框、总桌台回基线、历史订单详情仍显示桌名 ----
                card = card_of('测试-桌B')
                card.locator('[data-del-table]').click()
                assert dialog_log[-1] == '删除后不可恢复，顾客扫码将提示桌台码无效，历史订单仍会保留。确认删除「测试-桌B」？'
                page.get_by_text('桌台已删除').wait_for()
                card.wait_for(state='detached')
                assert all(t['id'] != table_id for t in table_api())
                page.wait_for_function("n => document.querySelector('.table-summary div:nth-child(3)').innerText.includes(String(n))",
                                       arg=baseline, timeout=15000)
                assert overview_total() == baseline
                page.locator('[data-view=orders]').click()
                page.locator('#orderSeg button[data-tab="completed"]').click()
                done_card = page.locator('.order-card', has_text='测试-桌B').first
                done_card.wait_for()
                done_card.locator('[data-order-details]').click()
                detail = page.locator('.sheet.show'); detail.wait_for()
                assert '桌台：测试-桌B' in detail.inner_text()
                detail.locator('[data-close]').click()  # 详情弹窗重绘后只剩自己的「关闭」按钮
                page.locator('.sheet').wait_for(state='detached')

                assert not errors, errors
                browser.close(); print('PASS: table toasts, seat/name validation, QR rotation, release and delete flows')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

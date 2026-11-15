"""Merchant menu validation and category workflows against an isolated backend."""
import base64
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
                ctx = browser.new_context(service_workers='block'); page = ctx.new_page(); errors = []; confirms = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', lambda dialog: (confirms.append(dialog.message), dialog.accept()))
                page.goto(base + '/m/'); page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=dishes]').click(); page.locator('#manageCategories').click()
                new_category = page.locator('.sheet.show .category-edit[data-category-id=""]')
                new_category.locator('.category-name').fill('验收分类'); new_category.locator('.category-sort').fill('3')
                new_category.locator('[data-category-action=save]').click()
                page.wait_for_function("Array.from(document.querySelectorAll('.sheet.show .category-name')).some(x => x.value === '验收分类')")
                page.locator('.sheet.show [data-category-close]').click(); page.locator('#addDishBtn').click()
                page.locator('.sheet.show #dishName').fill('精确价格菜'); page.locator('.sheet.show #dishCategory').select_option(label='验收分类')
                page.locator('.sheet.show #dishPrice').fill('1.234'); page.locator('.sheet.show #saveDish').click()
                page.get_by_text('请输入非负价格，最多两位小数').wait_for()
                page.locator('.sheet.show #dishPrice').fill('0.29'); page.locator('.sheet.show #saveDish').click()
                page.locator('.dish-row .info', has_text='精确价格菜').wait_for()
                token = page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                headers = {'Authorization': 'Bearer ' + token}
                dishes = ctx.request.get(base + '/api/v1/merchant/dishes', headers=headers).json()['data']['list']
                dish = next(item for item in dishes if item['name'] == '精确价格菜')
                assert dish['price'] == 29
                assert ctx.request.put(base + '/api/v1/merchant/dishes/' + dish['id'], headers=headers,
                                       data={'image': '/uploads/original.png'}).ok
                # Refresh the list so editing begins with the saved image.
                page.locator('[data-view=orders]').click(); page.locator('[data-view=dishes]').click()
                page.locator('.dish-row .info', has_text='精确价格菜').click()
                editor = page.get_by_role('dialog', name='编辑菜品')
                image_input = editor.locator('#dishImage')
                image_input.set_input_files({'name': 'too-large.png', 'mimeType': 'image/png', 'buffer': b'x' * (5 * 1024 * 1024 + 1)})
                page.get_by_text('图片不要超过 5MB').wait_for()
                # Simulate a server failure: the saved image must survive and the
                # merchant can retry on the same form.
                ctx.route('**/api/v1/merchant/uploads?*', lambda route: route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"上传失败，请重试"}'))
                png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a4N8AAAAASUVORK5CYII=')
                image_input.set_input_files({'name': 'retry.png', 'mimeType': 'image/png', 'buffer': png})
                page.get_by_text('上传失败，请重试').wait_for()
                editor.locator('#saveDish').click(); editor.wait_for(state='detached')
                saved = ctx.request.get(base + '/api/v1/merchant/dishes', headers=headers).json()['data']['list']
                assert next(item for item in saved if item['id'] == dish['id'])['image'] == '/uploads/original.png'
                ctx.unroute('**/api/v1/merchant/uploads?*')
                page.locator('.dish-row .info', has_text='精确价格菜').click()
                editor = page.get_by_role('dialog', name='编辑菜品')
                editor.locator('#dishImage').set_input_files({'name': 'retry.png', 'mimeType': 'image/png', 'buffer': png})
                page.get_by_text('图片已上传').wait_for()
                editor.locator('#saveDish').click(); editor.wait_for(state='detached')
                saved = ctx.request.get(base + '/api/v1/merchant/dishes', headers=headers).json()['data']['list']
                # F-M013：商家端上传后存相对路径 /uploads/…，顾客端同源加载不依赖上传时的访问地址
                assert next(item for item in saved if item['id'] == dish['id'])['image'].startswith('/uploads/')
                assert next(item for item in saved if item['id'] == dish['id'])['image'] != '/uploads/original.png'
                session = ctx.request.post(base + '/api/v1/sessions', data={'tableCode': 't-a1b2c3'}).json()['data']
                customer = {'Authorization': 'Bearer ' + session['tableToken']}
                def customer_menu():
                    return [d for c in ctx.request.get(base + '/api/v1/menu', headers=customer).json()['data']['categories'] for d in c['dishes']]
                # 联调 C8/C9（F-M013）：商家端维护的菜单信息与图片即顾客端 web 所见；
                # 顾客端菜单数据来自 GET /api/v1/menu，图片为相对路径、任意部署地址同源可达。
                ctx.request.put(base + '/api/v1/merchant/dishes/' + dish['id'], headers=headers,
                                data={'name': '精确价格菜改', 'price': 550})
                renamed = next(d for d in customer_menu() if d['id'] == dish['id'])
                assert renamed['name'] == '精确价格菜改' and renamed['price'] == 550
                stored_image = renamed['image']
                assert stored_image.startswith('/uploads/')
                picture = ctx.request.get(base + stored_image)
                assert picture.status == 200 and picture.headers['content-type'].startswith('image/')
                def choose_status(status):
                    row = page.locator('.dish-row[data-dish="' + dish['id'] + '"]')
                    with page.expect_response(lambda r: r.request.method == 'PATCH' and r.url.endswith('/dishes/' + dish['id'] + '/status')) as result:
                        row.locator('[data-set="' + status + '"]').click()
                    assert result.value.ok
                    page.wait_for_function("([id,status]) => document.querySelector('[data-dish=\"'+id+'\"] [data-set=\"'+status+'\"]')?.classList.contains(status)", arg=[dish['id'], status])
                choose_status('soldout')
                assert next(d for d in customer_menu() if d['id'] == dish['id'])['status'] == 'soldout'
                body = {'items': [{'dishId': dish['id'], 'quantity': 1, 'confirmedPrice': 550}], 'clientOrderNo': 'menu-state-test'}
                assert ctx.request.post(base + '/api/v1/orders', headers=customer, data=body).json()['code'] == 1001
                choose_status('off')
                assert all(d['id'] != dish['id'] for d in customer_menu())
                assert ctx.request.post(base + '/api/v1/orders', headers=customer, data=body).json()['code'] == 1001
                choose_status('on')
                assert next(d for d in customer_menu() if d['id'] == dish['id'])['status'] == 'on'
                assert ctx.request.post(base + '/api/v1/orders', headers=customer, data=body).json()['code'] == 0
                page.locator('#dishSearch').fill('精确价格'); page.locator('#applyDishFilter').click()
                assert page.locator('.dish-row').count() == 1
                page.locator('#dishSearch').fill(''); page.locator('#applyDishFilter').click()
                page.locator('#manageCategories').click()
                row = page.locator('.sheet.show .category-edit').filter(has=page.locator('.category-name[value="验收分类"]'))
                row.locator('[data-category-action=delete]').click()
                page.wait_for_function("!Array.from(document.querySelectorAll('.sheet.show .category-name')).some(x => x.value === '验收分类')")
                assert any('菜品将全部下架' in item for item in confirms)
                updated = ctx.request.get(base + '/api/v1/merchant/dishes', headers=headers).json()['data']['list']
                assert next(item for item in updated if item['id'] == dish['id'])['status'] == 'off'
                page.locator('.sheet.show [data-category-close]').click()
                page.locator('.dish-row .info', has_text='精确价格菜').wait_for()
                # —— 变更 010：行内删除按钮（店长可见、强确认）——
                assert page.locator('.dish-row .btns [data-del]').count() == page.locator('.dish-row').count()
                batch_category = ctx.request.post(base + '/api/v1/merchant/categories', headers=headers, data={'name': '批删分类'}).json()['data']
                page.locator('[data-view=orders]').click(); page.locator('[data-view=dishes]').click()
                page.locator('#addDishBtn').click()
                page.locator('.sheet.show #dishName').fill('待删菜品'); page.locator('.sheet.show #dishCategory').select_option(label='批删分类')
                page.locator('.sheet.show #dishPrice').fill('6.00'); page.locator('.sheet.show #saveDish').click()
                page.locator('.dish-row .info', has_text='待删菜品').wait_for()
                page.locator('.dish-row', has_text='待删菜品').locator('[data-del]').click()
                page.wait_for_function("!Array.from(document.querySelectorAll('.dish-row .n')).some(x => x.textContent === '待删菜品')")
                assert any('删除菜品后不可恢复' in item for item in confirms)
                assert all(d['name'] != '待删菜品' for d in customer_menu())
                ctx.request.post(base + '/api/v1/merchant/dishes', headers=headers,
                                 data={'name': '批删菜品A', 'price': 300, 'categoryId': batch_category['id']})
                ctx.request.post(base + '/api/v1/merchant/dishes', headers=headers,
                                 data={'name': '批删菜品B', 'price': 400, 'categoryId': batch_category['id']})
                page.locator('[data-view=orders]').click(); page.locator('[data-view=dishes]').click()
                page.locator('.dish-row .info', has_text='批删菜品B').wait_for()
                # —— 变更 010：多选模式（勾选 / 全选 / 计数 / 取消 / 切换筛选清空）——
                page.locator('#multiSelectBtn').click()
                assert page.locator('.dish-row input[data-check]').count() == page.locator('.dish-row').count()
                assert page.locator('#batchDeleteBtn').count() == 1  # 店长可见「删除所选」
                assert page.locator('#batchCount').inner_text() == '已选 0 项'
                page.locator('#dishSearch').fill('批删'); page.locator('#applyDishFilter').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 0 项'")
                page.locator('#batchSelectAll').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 2 项'")
                # 多选下点击行切换勾选，不再打开编辑表单
                page.locator('.dish-row .info', has_text='批删菜品A').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 1 项'")
                assert page.locator('.sheet.show').count() == 0
                page.locator('#batchCancelBtn').click()
                page.locator('#multiSelectBtn').wait_for()
                assert page.locator('.dish-row input[data-check]').count() == 0
                # 批量改状态：清空筛选后全选全部菜品，轻确认后列表与顾客端一致
                page.locator('#dishSearch').fill(''); page.locator('#applyDishFilter').click()
                page.locator('#multiSelectBtn').click()
                total = page.locator('.dish-row').count()
                page.locator('#batchSelectAll').click()
                page.wait_for_function("n => document.getElementById('batchCount').textContent === '已选 ' + n + ' 项'", arg=total)
                page.locator('[data-batch-status=soldout]').click()
                page.get_by_text('已更新 ' + str(total) + ' 项').wait_for()
                page.wait_for_function("Array.from(document.querySelectorAll('.dish-row')).every(r => r.querySelector('[data-set=soldout]').classList.contains('soldout'))")
                assert customer_menu() and all(d['status'] == 'soldout' for d in customer_menu())
                order_body = {'items': [{'dishId': dish['id'], 'quantity': 1, 'confirmedPrice': 550}], 'clientOrderNo': 'batch-status-test'}
                assert ctx.request.post(base + '/api/v1/orders', headers=customer, data=order_body).json()['code'] == 1001
                page.locator('[data-batch-status=on]').click()
                page.get_by_text('已更新 ' + str(total) + ' 项').wait_for()
                page.wait_for_function("Array.from(document.querySelectorAll('.dish-row')).every(r => r.querySelector('[data-set=on]').classList.contains('on'))")
                assert all(d['status'] == 'on' for d in customer_menu())
                assert ctx.request.post(base + '/api/v1/orders', headers=customer, data=order_body).json()['code'] == 0
                # 批量失败：请求被拦截为失败后，列表刷新回真实状态（防重复口径与单条一致）
                ctx.route('**/api/v1/merchant/dishes/batch-status', lambda route: route.fulfill(
                    status=503, content_type='application/json', body='{"code":5000,"message":"批量失败模拟"}'))
                page.locator('#dishSearch').fill('批删'); page.locator('#applyDishFilter').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 0 项'")
                page.locator('#batchSelectAll').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 2 项'")
                page.locator('[data-batch-status=off]').click()
                page.get_by_text('批量失败模拟').wait_for()
                page.wait_for_function("Array.from(document.querySelectorAll('.dish-row')).every(r => r.querySelector('[data-set=on]').classList.contains('on'))")
                ctx.unroute('**/api/v1/merchant/dishes/batch-status')
                # 批量删除：强确认列数量，成功后退出多选模式并刷新
                page.locator('#batchDeleteBtn').click()
                page.get_by_text('删除 2 项').wait_for()
                page.locator('#multiSelectBtn').wait_for()
                page.wait_for_function("!Array.from(document.querySelectorAll('.dish-row .n')).some(x => x.textContent === '批删菜品A')")
                page.locator('#dishSearch').fill(''); page.locator('#applyDishFilter').click()
                page.locator('.dish-row .info').first.wait_for()
                # 接口边界：去重、部分成功、上限与非法参数
                created = ctx.request.post(base + '/api/v1/merchant/dishes', headers=headers,
                                           data={'name': '接口删除菜', 'price': 500, 'categoryId': batch_category['id']}).json()['data']
                status_dish = ctx.request.post(base + '/api/v1/merchant/dishes', headers=headers,
                                               data={'name': '接口状态菜', 'price': 600, 'categoryId': batch_category['id']}).json()['data']
                partial = ctx.request.post(base + '/api/v1/merchant/dishes/batch-delete', headers=headers,
                                           data={'ids': [created['id'], created['id'], 'd_missing99']}).json()['data']
                assert partial == {'deleted': [created['id']], 'missing': ['d_missing99']}
                assert all(d['name'] != '接口删除菜' for d in customer_menu())
                assert ctx.request.post(base + '/api/v1/merchant/dishes/batch-delete', headers=headers, data={'ids': []}).json()['code'] == 4000
                assert ctx.request.post(base + '/api/v1/merchant/dishes/batch-delete', headers=headers, data={'ids': ['x'] * 101}).json()['code'] == 4000
                assert ctx.request.patch(base + '/api/v1/merchant/dishes/batch-status', headers=headers,
                                         data={'ids': [status_dish['id']], 'status': 'banana'}).json()['code'] == 4000
                assert ctx.request.patch(base + '/api/v1/merchant/dishes/batch-status', headers=headers,
                                         data={'ids': [], 'status': 'on'}).json()['code'] == 4000
                batch_off = ctx.request.patch(base + '/api/v1/merchant/dishes/batch-status', headers=headers,
                                              data={'ids': [status_dish['id'], 'd_ghost'], 'status': 'off'}).json()['data']
                assert batch_off == {'updated': 1, 'missing': ['d_ghost']}
                assert all(d['id'] != status_dish['id'] for d in customer_menu())
                batch_on = ctx.request.patch(base + '/api/v1/merchant/dishes/batch-status', headers=headers,
                                             data={'ids': [status_dish['id'], status_dish['id']], 'status': 'on'}).json()['data']
                assert batch_on == {'updated': 1, 'missing': []}
                assert next(d for d in customer_menu() if d['id'] == status_dish['id'])['status'] == 'on'
                # UI：missing 项按「跳过」提示（模拟部分成功响应）
                page.locator('[data-view=orders]').click(); page.locator('[data-view=dishes]').click()
                page.locator('.dish-row .info', has_text='接口状态菜').wait_for()
                ctx.route('**/api/v1/merchant/dishes/batch-delete', lambda route: route.fulfill(
                    status=200, content_type='application/json', body='{"code":0,"data":{"deleted":["mock-a"],"missing":["mock-z"]}}'))
                page.locator('#multiSelectBtn').click()
                page.locator('.dish-row .info', has_text='接口状态菜').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 1 项'")
                page.locator('#batchDeleteBtn').click()
                page.get_by_text('删除 1 项、跳过 1 项').wait_for()
                ctx.unroute('**/api/v1/merchant/dishes/batch-delete')
                page.locator('#multiSelectBtn').wait_for()
                assert not errors, errors
                browser.close(); print('PASS: category CRUD, exact prices, search and deletion effects')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

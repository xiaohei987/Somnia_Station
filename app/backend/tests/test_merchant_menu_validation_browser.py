"""Merchant menu toasts, form validation and batch workflows against a disposable backend."""
# 对应测试文档 001：D-1、D-2、D-4、D-5、D-6①、D-7①、D-9、D-10、D-11、D-12、D-13①、D-14、D-15、D-17、D-18、D-19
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
                ctx = browser.new_context(service_workers='block'); page = ctx.new_page(); errors = []
                dialog_log = []; dialog_actions = []  # 弹窗文案依序记录；动作队列缺省 accept，取消用例提前塞 dismiss
                def handle_dialog(dialog):
                    dialog_log.append(dialog.message)
                    action = dialog_actions.pop(0) if dialog_actions else 'accept'
                    if action == 'dismiss': dialog.dismiss()
                    else: dialog.accept()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', handle_dialog)
                page.goto(base + '/m/'); page.locator('#username').fill('manager'); page.locator('#password').fill('manager123')
                page.locator('#doLogin').click(); page.locator('#logoutBtn').wait_for()
                page.locator('[data-view=dishes]').click(); page.locator('.dish-row').first.wait_for()
                token = page.evaluate("JSON.parse(localStorage.getItem('somnia:merchant:session')).accessToken")
                headers = {'Authorization': 'Bearer ' + token}
                def dish_api():
                    return ctx.request.get(base + '/api/v1/merchant/dishes', headers=headers).json()['data']['list']
                def dish_by(dish_id):
                    return next(item for item in dish_api() if item['id'] == dish_id)
                session = ctx.request.post(base + '/api/v1/sessions', data={'tableCode': 't-a1b2c3'}).json()['data']
                customer = {'Authorization': 'Bearer ' + session['tableToken']}
                def customer_menu():
                    return [d for c in ctx.request.get(base + '/api/v1/menu', headers=customer).json()['data']['categories'] for d in c['dishes']]
                def reload_dishes():
                    page.locator('[data-view=orders]').click(); page.locator('[data-view=dishes]').click()
                def close_sheet():
                    page.locator('.sheet.show [data-sheet-close]').click(); page.locator('.sheet').wait_for(state='detached')
                def open_editor(name_text):
                    page.locator('.sheet').wait_for(state='detached')
                    page.locator('.dish-row .info', has_text=name_text).click()
                    return page.get_by_role('dialog', name='编辑菜品')

                # ---- D-1：新增分类与菜品，toast 文案 ----
                page.locator('#manageCategories').click()
                new_category = page.locator('.sheet.show .category-edit[data-category-id=""]')
                new_category.locator('.category-name').fill('测试-分类')
                new_category.locator('[data-category-action=save]').click()
                page.get_by_text('分类已保存', exact=True).wait_for()
                page.wait_for_function("Array.from(document.querySelectorAll('.sheet.show .category-name')).some(x => x.value === '测试-分类')")
                page.locator('.sheet.show [data-category-close]').click()
                def create_dish_via_page(name, price, description=''):
                    page.locator('#addDishBtn').click()
                    sheet = page.locator('.sheet.show')
                    sheet.locator('#dishName').fill(name); sheet.locator('#dishPrice').fill(price)
                    sheet.locator('#dishCategory').select_option(label='测试-分类')
                    if description: sheet.locator('#dishDesc').fill(description)
                    sheet.locator('#saveDish').click()
                    page.get_by_text('已保存', exact=True).wait_for()
                    page.locator('.dish-row .info', has_text=name).wait_for()
                    page.locator('.sheet').wait_for(state='detached')
                create_dish_via_page('测试-菜品A', '12.50', '真机测试用')
                create_dish_via_page('测试-菜品B', '8.00')
                dish_a = dish_by(next(item['id'] for item in dish_api() if item['name'] == '测试-菜品A'))
                dish_b = dish_by(next(item['id'] for item in dish_api() if item['name'] == '测试-菜品B'))
                assert dish_a['price'] == 1250 and dish_b['price'] == 800

                # ---- D-2：名称清空 / 价格 100001 的提示，且不保存 ----
                editor = open_editor('测试-菜品A')
                editor.locator('#dishName').fill(''); editor.locator('#saveDish').click()
                page.get_by_text('菜品名称须为 1 至 60 个字').wait_for()
                editor.locator('#dishName').fill('测试-菜品A'); editor.locator('#dishPrice').fill('100001')
                editor.locator('#saveDish').click()
                page.get_by_text('价格不能超过 100000 元').wait_for()
                close_sheet()
                current = dish_by(dish_a['id'])
                assert current['name'] == '测试-菜品A' and current['price'] == 1250

                # ---- D-4：先给菜一张真图；超 5MB 与非图片被拒且原图不被替换 ----
                editor = open_editor('测试-菜品A')
                png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a4N8AAAAASUVORK5CYII=')
                editor.locator('#dishImage').set_input_files({'name': 'original.png', 'mimeType': 'image/png', 'buffer': png})
                page.get_by_text('图片已上传').wait_for()
                editor.locator('#saveDish').click(); page.get_by_text('已保存', exact=True).wait_for()
                saved_image = dish_by(dish_a['id'])['image']
                assert saved_image.startswith('/uploads/')
                reload_dishes()
                editor = open_editor('测试-菜品A')
                thumb_src = editor.locator('.dish-form-thumb').get_attribute('src')
                assert thumb_src == saved_image
                editor.locator('#dishImage').set_input_files({'name': 'too-large.png', 'mimeType': 'image/png', 'buffer': b'x' * (5 * 1024 * 1024 + 1)})
                page.get_by_text('图片不要超过 5MB').wait_for()
                assert editor.locator('.dish-form-thumb').get_attribute('src') == thumb_src
                editor.locator('#dishImage').set_input_files({'name': 'note.pdf', 'mimeType': 'application/pdf', 'buffer': b'%PDF-1.4 not-an-image'})
                page.get_by_text('请选择 JPEG、PNG、WebP 或 GIF 图片').wait_for()
                assert editor.locator('.dish-form-thumb').get_attribute('src') == thumb_src
                close_sheet()
                assert dish_by(dish_a['id'])['image'] == saved_image

                # ---- D-5：搜索、分类筛选与恢复全部 ----
                total = len(dish_api())
                page.locator('#dishSearch').fill('测试-'); page.locator('#applyDishFilter').click()
                page.locator('.dish-row .info', has_text='测试-菜品A').wait_for()
                assert page.locator('.dish-row').count() == 2
                assert set(page.locator('.dish-row .n').all_inner_texts()) == {'测试-菜品A', '测试-菜品B'}
                page.locator('#dishSearch').fill('')
                page.locator('#dishFilter').select_option(label='测试-分类'); page.locator('#applyDishFilter').click()
                page.wait_for_timeout(200)
                assert page.locator('.dish-row').count() == 2
                assert set(page.locator('.dish-row .n').all_inner_texts()) == {'测试-菜品A', '测试-菜品B'}
                page.locator('#dishFilter').select_option(label='全部分类'); page.locator('#applyDishFilter').click()
                page.locator('.dish-row .info', has_text='测试-菜品A').wait_for()
                assert page.locator('.dish-row').count() == total

                # ---- D-6① / D-7①：售罄、下架均无二次确认，toast「已更新」 ----
                row_a = page.locator('.dish-row[data-dish="' + dish_a['id'] + '"]')
                no_confirm_baseline = len(dialog_log)
                row_a.locator('[data-set=soldout]').click()
                page.get_by_text('已更新', exact=True).wait_for()
                assert len(dialog_log) == no_confirm_baseline
                page.wait_for_function("id => document.querySelector('[data-dish=\"'+id+'\"] [data-set=soldout]')?.classList.contains('soldout')", arg=dish_a['id'])
                assert dish_by(dish_a['id'])['status'] == 'soldout'
                row_a.locator('[data-set=off]').click()
                page.get_by_text('已更新', exact=True).wait_for()
                assert len(dialog_log) == no_confirm_baseline
                page.wait_for_function("id => document.querySelector('[data-dish=\"'+id+'\"] [data-set=off]')?.classList.contains('off')", arg=dish_a['id'])
                assert dish_by(dish_a['id'])['status'] == 'off'
                row_a.locator('[data-set=on]').click()
                page.wait_for_function("id => document.querySelector('[data-dish=\"'+id+'\"] [data-set=on]')?.classList.contains('on')", arg=dish_a['id'])

                # ---- D-9：多选模式 ----
                page.locator('#multiSelectBtn').click()
                assert page.locator('.dish-row input[data-check]').count() == page.locator('.dish-row').count()
                page.locator('input[data-check="' + dish_a['id'] + '"]').check()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 1 项'")
                page.locator('input[data-check="' + dish_b['id'] + '"]').check()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 2 项'")
                # ② 切换筛选清空已选；「全选」只选中当前筛选结果
                page.locator('#dishSearch').fill('测试-'); page.locator('#applyDishFilter').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 0 项'")
                page.locator('#batchSelectAll').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 2 项'")
                page.locator('#dishFilter').select_option(label='牛羊猪肉串'); page.locator('#applyDishFilter').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 0 项'")
                page.locator('#dishSearch').fill(''); page.locator('#dishFilter').select_option(label='全部分类')
                page.locator('#applyDishFilter').click()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 0 项'")
                # ③ 未勾选直接下架
                page.locator('[data-batch-status=off]').click()
                page.get_by_text('请先勾选菜品').wait_for()
                assert len(dialog_log) == no_confirm_baseline
                # ④ 下架确认框文案精确；先取消（状态不变）再确定
                page.locator('input[data-check="' + dish_a['id'] + '"]').check()
                page.locator('input[data-check="' + dish_b['id'] + '"]').check()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 2 项'")
                dialog_actions.append('dismiss')
                page.locator('[data-batch-status=off]').click()
                assert dialog_log[-1] == '将把所选 2 项菜品设为「下架」，状态变更立即影响顾客端，确认？'
                assert dish_by(dish_a['id'])['status'] == 'on' and dish_by(dish_b['id'])['status'] == 'on'
                page.locator('[data-batch-status=off]').click()
                assert dialog_log[-1] == '将把所选 2 项菜品设为「下架」，状态变更立即影响顾客端，确认？'
                page.get_by_text('已更新 2 项').wait_for()
                page.wait_for_function("id => document.querySelector('[data-dish=\"'+id+'\"] [data-set=off]')?.classList.contains('off')", arg=dish_a['id'])
                assert all(item['id'] not in (dish_a['id'], dish_b['id']) for item in customer_menu())
                # ⑤ 取消回到普通模式
                page.locator('#batchCancelBtn').click()
                page.locator('#multiSelectBtn').wait_for()
                assert page.locator('.dish-row input[data-check]').count() == 0

                # ---- D-10：批量上架恢复顾客端可见 ----
                page.locator('#multiSelectBtn').click()
                page.locator('input[data-check="' + dish_a['id'] + '"]').check()
                page.locator('input[data-check="' + dish_b['id'] + '"]').check()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 2 项'")
                page.locator('[data-batch-status=on]').click()
                assert dialog_log[-1] == '将把所选 2 项菜品设为「上架」，状态变更立即影响顾客端，确认？'
                page.get_by_text('已更新 2 项').wait_for()
                page.wait_for_function("id => document.querySelector('[data-dish=\"'+id+'\"] [data-set=on]')?.classList.contains('on')", arg=dish_a['id'])
                visible = {item['id']: item['status'] for item in customer_menu()}
                assert visible[dish_a['id']] == 'on' and visible[dish_b['id']] == 'on'
                # 批量状态不退出多选，行内删除前先回普通模式
                page.locator('#batchCancelBtn').click()
                page.locator('#multiSelectBtn').wait_for()

                # ---- D-11：行内删除（强确认文案精确，取消不删） ----
                row_b = page.locator('.dish-row[data-dish="' + dish_b['id'] + '"]')
                dialog_actions.append('dismiss')
                row_b.locator('[data-del]').click()
                assert dialog_log[-1] == '删除菜品后不可恢复，确认？'
                assert dish_by(dish_b['id'])['name'] == '测试-菜品B'
                row_b.locator('[data-del]').click()
                assert dialog_log[-1] == '删除菜品后不可恢复，确认？'
                page.get_by_text('已删除', exact=True).wait_for()
                page.wait_for_function("id => !document.querySelector('[data-dish=\"'+id+'\"]')", arg=dish_b['id'])
                assert all(item['id'] != dish_b['id'] for item in customer_menu())

                # ---- D-12：批量删除（文案含数量，成功后自动退出多选） ----
                ctx.request.post(base + '/api/v1/merchant/dishes', headers=headers,
                                 data={'name': '测试-菜品C', 'price': 300, 'categoryId': dish_a['categoryId']})
                ctx.request.post(base + '/api/v1/merchant/dishes', headers=headers,
                                 data={'name': '测试-菜品D', 'price': 400, 'categoryId': dish_a['categoryId']})
                reload_dishes()
                page.locator('.dish-row .info', has_text='测试-菜品C').wait_for()
                dish_c = next(item for item in dish_api() if item['name'] == '测试-菜品C')
                dish_d = next(item for item in dish_api() if item['name'] == '测试-菜品D')
                page.locator('#multiSelectBtn').click()
                page.locator('input[data-check="' + dish_c['id'] + '"]').check()
                page.locator('input[data-check="' + dish_d['id'] + '"]').check()
                page.wait_for_function("document.getElementById('batchCount').textContent === '已选 2 项'")
                page.locator('#batchDeleteBtn').click()
                assert dialog_log[-1] == '删除菜品后不可恢复，将删除所选 2 项，确认？'
                page.get_by_text('删除 2 项').wait_for()
                page.wait_for_function("id => !document.querySelector('[data-dish=\"'+id+'\"]')", arg=dish_c['id'])
                page.wait_for_function("id => !document.querySelector('[data-dish=\"'+id+'\"]')", arg=dish_d['id'])
                page.locator('#multiSelectBtn').wait_for()
                assert page.locator('.dish-row input[data-check]').count() == 0

                # ---- D-13①：规格组「辣度」+ 必选，接口回读 skus 价格与必选标记 ----
                editor = open_editor('测试-菜品A')
                editor.locator('[data-spec-action=add-group]').click()
                editor.locator('[data-spec=group-name]').fill('辣度')
                editor.locator('[data-spec=option-name][data-o="0"]').fill('微辣')
                editor.locator('[data-spec=option-price][data-o="0"]').fill('0')
                editor.locator('[data-spec-action=add-option]').click()
                editor.locator('[data-spec=option-name][data-o="1"]').fill('中辣')
                editor.locator('[data-spec=option-price][data-o="1"]').fill('2')
                editor.locator('[data-spec=required]').check()
                editor.locator('#saveDish').click()
                page.get_by_text('已保存', exact=True).wait_for()
                spec_dish = dish_by(dish_a['id'])
                group = spec_dish['specs'][0]
                assert group['name'] == '辣度' and group['required'] is True
                assert [(o['name'], o['priceDelta']) for o in group['options']] == [('微辣', 0), ('中辣', 200)]
                assert len(spec_dish['skus']) == 2
                assert sorted(sku['price'] for sku in spec_dish['skus']) == [1250, 1450]

                # ---- D-14：分类改名 + 排序 0 → 排到菜单分类最前 ----
                page.locator('#manageCategories').click()
                row = page.locator('.sheet.show .category-edit').filter(has=page.locator('.category-name[value="测试-分类"]'))
                row.locator('.category-name').fill('测试-分类B'); row.locator('.category-sort').fill('0')
                row.locator('[data-category-action=save]').click()
                page.get_by_text('分类已保存', exact=True).wait_for()
                categories = ctx.request.get(base + '/api/v1/menu', headers=customer).json()['data']['categories']
                assert categories[0]['name'] == '测试-分类B' and categories[0]['sort'] == 0

                # ---- D-15：分类名称清空 / 排序 1000 的提示，均不保存 ----
                row = page.locator('.sheet.show .category-edit').filter(has=page.locator('.category-name[value="测试-分类B"]'))
                row.locator('.category-name').fill('')
                row.locator('[data-category-action=save]').click()
                page.get_by_text('分类名称须为 1 至 30 个字，排序须为 0 至 999 的整数').wait_for()
                row.locator('.category-name').fill('测试-分类B'); row.locator('.category-sort').fill('1000')
                row.locator('[data-category-action=save]').click()
                page.get_by_text('分类名称须为 1 至 30 个字，排序须为 0 至 999 的整数').wait_for()
                categories = ctx.request.get(base + '/api/v1/menu', headers=customer).json()['data']['categories']
                assert categories[0]['name'] == '测试-分类B' and categories[0]['sort'] == 0
                close_sheet()

                # ---- D-17 / D-18 / D-19：菜品字段边界 ----
                ctx.request.post(base + '/api/v1/merchant/dishes', headers=headers,
                                 data={'name': '边界菜', 'price': 100, 'categoryId': dish_a['categoryId']})
                reload_dishes()
                page.locator('.dish-row .info', has_text='边界菜').wait_for()
                # D-17：名称 1 字 / 60 字可保存；61 字被输入框截断到 60 字
                editor = open_editor('边界菜')
                editor.locator('#dishName').fill('界'); editor.locator('#saveDish').click()
                page.get_by_text('已保存', exact=True).wait_for()
                assert dish_by(next(item['id'] for item in dish_api() if item['name'] == '界'))['name'] == '界'
                editor = open_editor('界')
                editor.locator('#dishName').fill('名' * 60); editor.locator('#saveDish').click()
                page.get_by_text('已保存', exact=True).wait_for()
                assert len(next(item['name'] for item in dish_api() if item['name'].startswith('名'))) == 60
                editor = open_editor('名')
                editor.locator('#dishName').fill('')
                page.locator('.sheet.show #dishName').click()
                page.keyboard.insert_text('乙' * 61)
                assert page.locator('.sheet.show #dishName').input_value() == '乙' * 60
                editor.locator('#saveDish').click()
                page.get_by_text('已保存', exact=True).wait_for()
                assert len(next(item['name'] for item in dish_api() if item['name'].startswith('乙'))) == 60
                # D-18：价格边界
                editor = open_editor('乙')
                editor.locator('#dishPrice').fill('0'); editor.locator('#saveDish').click()
                page.get_by_text('已保存', exact=True).wait_for()
                assert dish_by(next(item['id'] for item in dish_api() if item['name'].startswith('乙')))['price'] == 0
                editor = open_editor('乙')
                editor.locator('#dishPrice').fill('100000'); editor.locator('#saveDish').click()
                page.get_by_text('已保存', exact=True).wait_for()
                assert dish_by(next(item['id'] for item in dish_api() if item['name'].startswith('乙')))['price'] == 10000000
                editor = open_editor('乙')
                editor.locator('#dishPrice').fill('100000.01'); editor.locator('#saveDish').click()
                page.get_by_text('价格不能超过 100000 元').wait_for()
                editor.locator('#dishPrice').fill('-1'); editor.locator('#saveDish').click()
                page.get_by_text('请输入非负价格，最多两位小数').wait_for()
                editor.locator('#dishPrice').fill(''); editor.locator('#saveDish').click()
                page.get_by_text('请输入非负价格，最多两位小数').wait_for()
                editor.locator('#dishPrice').fill('1.005'); editor.locator('#saveDish').click()
                page.get_by_text('请输入非负价格，最多两位小数').wait_for()
                # D-19：描述 3000 字保存并完整回显（先把价格改回合法值）
                editor.locator('#dishPrice').fill('9.90')
                long_desc = '描' * 3000
                editor.locator('#dishDesc').fill(long_desc); editor.locator('#saveDish').click()
                page.get_by_text('已保存', exact=True).wait_for()
                assert dish_by(next(item['id'] for item in dish_api() if item['name'].startswith('乙')))['description'] == long_desc
                editor = open_editor('乙')
                assert editor.locator('#dishDesc').input_value() == long_desc
                close_sheet()

                assert not errors, errors
                browser.close(); print('PASS: menu toasts, name/price/image/category validation and batch workflows')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()


if __name__ == '__main__': main()

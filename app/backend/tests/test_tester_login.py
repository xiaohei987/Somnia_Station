import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from somnia import db, security
from somnia.main import app
from somnia.seed import TEST_STORE_ID, deactivate_staff_accounts, seed, seed_tester


@pytest.fixture
def client():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    seed()
    seed_tester()
    yield TestClient(app)
    db._conn.close()
    db._conn = previous


def login(client, name, password):
    return client.post('/api/v1/auth/merchant/login', json={'username': name, 'password': password})


def headers(response):
    return {'Authorization': 'Bearer ' + response.json()['data']['accessToken']}


def test_tester_login_and_isolation(client):
    result = login(client, 'test', 'test123?')
    assert result.status_code == 200
    assert result.json()['data']['user']['isTester'] is True
    assert login(client, 'test', 'wrong').status_code == 401
    test_auth = headers(result)
    manager_auth = headers(login(client, 'manager', 'manager123'))
    assert client.get('/api/v1/merchant/store', headers=test_auth).json()['data']['id'] == TEST_STORE_ID
    real_store = client.get('/api/v1/merchant/store', headers=manager_auth).json()['data']
    assert client.put('/api/v1/merchant/store', headers=test_auth, json={'name': '测试改名'}).status_code == 200
    assert client.get('/api/v1/merchant/store', headers=manager_auth).json()['data'] == real_store
    assert client.post('/api/v1/merchant/categories', headers=test_auth, json={'name': '测试新分类'}).status_code == 200
    assert client.post('/api/v1/merchant/tables', headers=test_auth, json={'name': '测试新桌', 'seats': 4}).status_code == 200
    tables = client.get('/api/v1/merchant/tables', headers=test_auth).json()['data']['list']
    real = client.get('/api/v1/merchant/tables', headers=manager_auth).json()['data']['list']
    assert tables and real and not ({t['id'] for t in tables} & {t['id'] for t in real})
    assert client.put('/api/v1/merchant/tables/' + real[0]['id'], json={'name': 'bad'}, headers=test_auth).status_code == 404
    session = client.post('/api/v1/sessions', json={'tableCode': tables[0]['tableCode']}).json()['data']
    menu = client.get('/api/v1/menu', headers={'Authorization': 'Bearer ' + session['tableToken']}).json()['data']
    assert menu['store']['id'] == TEST_STORE_ID
    category_with_dishes = next(category for category in menu['categories'] if category['dishes'])
    table_auth = {'Authorization': 'Bearer ' + session['tableToken']}
    dish_id = category_with_dishes['dishes'][0]['id']
    order = client.post('/api/v1/orders', headers=table_auth,
                        json={'items': [{'dishId': dish_id, 'skuId': dish_id + '-bland', 'quantity': 1, 'confirmedPrice': category_with_dishes['dishes'][0]['price']}]} )
    assert order.status_code == 200, order.text
    order_id = order.json()['data']['orderId']
    assert client.get('/api/v1/merchant/orders/' + order_id, headers=test_auth).status_code == 200
    assert client.get('/api/v1/merchant/orders/' + order_id, headers=manager_auth).status_code == 404
    assert client.get('/api/v1/merchant/orders', headers=manager_auth).json()['data']['total'] == 0
    assert client.get('/api/v1/menu').json()['data']['store']['id'] != TEST_STORE_ID
    assert client.get('/api/v1/merchant/vmq/state', headers=test_auth).status_code == 403
    assert client.put('/api/v1/merchant/payment-codes', headers=test_auth, json={}).status_code == 403
    assert client.get('/api/v1/vmq/notify/' + TEST_STORE_ID).status_code == 403
    for path in ('pair-code', 'authorize', 'revoke'):
        assert client.post('https://testserver/api/v1/merchant/payment-listener/' + path, headers=test_auth).status_code == 403
    assert client.get('/api/v1/merchant/payment-listener/events', headers=test_auth).status_code == 403
    assert tables[0]['tableCode'] not in client.get('/').text


def test_existing_database_and_repeated_initialization(client):
    row = db.query_one('SELECT * FROM staff WHERE username=?', ('test',))
    db.execute("UPDATE stores SET name='保留测试数据' WHERE id=?", (TEST_STORE_ID,))
    assert seed_tester()['seeded'] is False
    assert db.query_one('SELECT name FROM stores WHERE id=?', (TEST_STORE_ID,))['name'] == '保留测试数据'
    assert db.query_one('SELECT password_hash FROM staff WHERE id=?', (row['id'],))['password_hash'] == row['password_hash']


def test_existing_username_not_overwritten(client):
    db.execute('DELETE FROM staff WHERE username=?', ('test',))
    db.execute('DELETE FROM stores WHERE id=?', (TEST_STORE_ID,))
    # 模拟遗留部署：手工插入一行店员角色账号，验证测试账号创建不会覆盖既有用户名
    store_id = db.query_one("SELECT store_id FROM staff WHERE username='manager'")['store_id']
    db.execute("INSERT INTO staff (id, store_id, username, password_hash, display_name, role, active, created_at)"
               " VALUES ('st_legacy', ?, 'test', ?, '遗留店员', 'staff', 1, '2020-01-01T00:00:00Z')",
               (store_id, security.hash_password('manager123')))
    assert seed_tester()['reason'] == 'test username or store ID already in use'
    assert login(client, 'test', 'test123?').status_code == 401
    assert login(client, 'test', 'manager123').status_code == 200


def test_staff_migration_revokes_all_sessions_and_preserves_order_history(client):
    """存量部署迁移（ADR-0003）：遗留店员账号的会话全部撤销、审计历史保留，且不可重复撤销。"""
    # 模拟遗留部署：手工重建一行店员角色账号（新部署不再播种店员账号）
    store_id = db.query_one("SELECT store_id FROM staff WHERE username='manager'")['store_id']
    db.execute("INSERT INTO staff (id, store_id, username, password_hash, display_name, role, active, created_at)"
               " VALUES ('st_legacy', ?, 'staff', ?, '小王', 'staff', 1, '2020-01-01T00:00:00Z')",
               (store_id, security.hash_password('staff123')))
    first = login(client, 'staff', 'staff123').json()['data']
    second = login(client, 'staff', 'staff123').json()['data']
    first_auth = {'Authorization': 'Bearer ' + first['accessToken']}
    second_auth = {'Authorization': 'Bearer ' + second['accessToken']}
    manager = headers(login(client, 'manager', 'manager123'))
    table = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']
    customer = {'Authorization': 'Bearer ' + table['tableToken']}
    response = client.post('/api/v1/orders', headers=customer, json={
        'items': [{'dishId': 'd3001', 'skuId': 'd3001-mid', 'quantity': 1, 'confirmedPrice': 500}],
        'clientOrderNo': 'staff-migration-accept',
    })
    assert response.status_code == 200, response.text
    order_id = response.json()['data']['orderId']
    assert client.post('/api/v1/merchant/orders/' + order_id + '/accept', headers=first_auth).status_code == 200
    before = client.get('/api/v1/merchant/orders/' + order_id, headers=manager).json()['data']
    staff_id = db.query_one("SELECT id FROM staff WHERE username='staff'")['id']
    assert db.query_one('SELECT accepted_by FROM orders WHERE id=?', (order_id,))['accepted_by'] == staff_id
    result = deactivate_staff_accounts()
    assert result['revokedSessions'] == 2
    for auth, session in ((first_auth, first), (second_auth, second)):
        assert client.get('/api/v1/auth/merchant/me', headers=auth).status_code == 401
        assert client.post('/api/v1/auth/merchant/refresh', json={'refreshToken': session['refreshToken'], 'requestId': 'a' * 32}).status_code == 401
    assert login(client, 'staff', 'staff123').status_code == 401
    assert login(client, 'manager', 'manager123').status_code == 200
    assert login(client, 'test', 'test123?').status_code == 200
    assert client.get('/api/v1/merchant/orders/' + order_id, headers=manager).json()['data'] == before
    assert db.query_one('SELECT accepted_by FROM orders WHERE id=?', (order_id,))['accepted_by'] == staff_id
    assert db.query_one('SELECT id FROM staff WHERE id=?', (staff_id,)) is not None
    assert deactivate_staff_accounts()['revokedSessions'] == 0


def test_tools_are_isolated_idempotent_and_reset_only_test_data(client):
    tester = headers(login(client, 'test', 'test123?'))
    manager = headers(login(client, 'manager', 'manager123'))
    url = '/api/v1/merchant/test-tools/operations'
    payload = {'requestId': 'request_orders_123', 'action': 'orders'}
    assert client.post(url, headers=manager, json=payload).status_code == 403
    first = client.post(url, headers=tester, json=payload)
    assert first.status_code == 200, first.text
    assert client.post(url, headers=tester, json=payload).json() == first.json()
    assert client.get(url + '/request_orders_123', headers=tester).json()['data']['result'] == first.json()['data']
    assert client.get(url + '/request_orders_123', headers=manager).status_code == 403
    assert client.post(url, headers=tester, json={'requestId': 'request_orders_123', 'action': 'reset'}).status_code == 409
    orders = client.get('/api/v1/merchant/orders', headers=tester).json()['data']
    assert orders['total'] == 4
    assert {order['status'] for order in orders['list']} == {'pending_accept', 'cooking', 'completed', 'cancelled'}
    assert client.get('/api/v1/merchant/orders', headers=manager).json()['data']['total'] == 0
    assert client.post(url, headers=tester, json={'requestId': 'request_call_123', 'action': 'call'}).status_code == 200
    assert client.get('/api/v1/merchant/service-calls', headers=tester).json()['data']['total'] == 1
    real_tables = client.get('/api/v1/merchant/tables', headers=manager).json()['data']
    real_session = client.post('/api/v1/sessions', json={'tableCode': real_tables['list'][0]['tableCode']}).json()['data']
    real_auth = {'Authorization': 'Bearer ' + real_session['tableToken']}
    real_menu = client.get('/api/v1/menu', headers=real_auth).json()['data']
    real_dish = real_menu['categories'][0]['dishes'][0]['id']
    real_order = client.post('/api/v1/orders', headers=real_auth, json={'items': [{'dishId': real_dish, 'skuId': real_dish + '-bland', 'quantity': 1, 'confirmedPrice': real_menu['categories'][0]['dishes'][0]['price']}]})
    assert real_order.status_code == 200, real_order.text
    real_order_id = real_order.json()['data']['orderId']
    real_call = client.post('/api/v1/service-calls', headers=real_auth, json={'kind': 'service'})
    assert real_call.status_code == 200
    real_call_id = real_call.json()['data']['id']
    real_tables = client.get('/api/v1/merchant/tables', headers=manager).json()['data']
    assert client.get('/api/v1/merchant/orders/' + real_order_id, headers=tester).status_code == 404
    assert client.post('/api/v1/merchant/service-calls/' + real_call_id + '/resolve', headers=tester).status_code == 404
    assert client.put('/api/v1/merchant/dishes/' + real_dish, headers=tester, json={'name': '越权修改'}).status_code == 404
    real_category = real_menu['categories'][0]['id']
    assert client.put('/api/v1/merchant/categories/' + real_category, headers=tester, json={'name': '越权修改'}).status_code == 404
    assert client.get('/api/v1/merchant/tables/' + real_tables['list'][0]['id'] + '/qrcode', headers=tester).status_code == 404
    assert client.get('/api/v1/merchant/stats/summary', headers=manager).json()['data']['orderCount'] == 1
    assert client.get('/api/v1/merchant/stats/summary', headers=tester).json()['data']['orderCount'] == 4
    manager_cursor = client.get('/api/v1/merchant/orders/events', headers=manager, params={'since': 0}).json()['data']['cursor']
    assert manager_cursor > 0
    assert client.post(url, headers=tester, json={'requestId': 'isolation_extra_orders', 'action': 'orders'}).status_code == 200
    manager_events = client.get('/api/v1/merchant/orders/events', headers=manager, params={'since': manager_cursor}).json()['data']
    assert manager_events['events'] == []
    assert client.get('/api/v1/merchant/orders/pending-snapshot', headers=manager).json()['data']['orderIds'] == [real_order_id]
    assert client.get('/api/v1/merchant/stats/summary', headers=manager).json()['data']['orderCount'] == 1
    response = client.post(url, headers=tester, json={'requestId': 'request_reset_123', 'action': 'reset'})
    assert response.status_code == 200, response.text
    assert client.get('/api/v1/merchant/orders', headers=tester).json()['data']['total'] == 0
    assert client.get('/api/v1/merchant/service-calls', headers=tester).json()['data']['total'] == 0
    assert client.get('/api/v1/merchant/tables', headers=manager).json()['data'] == real_tables
    assert client.get('/api/v1/merchant/orders/' + real_order_id, headers=manager).status_code == 200
    assert client.get('/api/v1/merchant/service-calls', headers=manager).json()['data']['total'] == 1
    assert client.get('/api/v1/merchant/store', headers=tester).status_code == 200
    assert client.post(url, headers=tester, json={'requestId': 'request_reset_123', 'action': 'reset'}).json() == response.json()


def test_concurrent_test_tool_retries_apply_once(client):
    tester = headers(login(client, 'test', 'test123?'))
    before = db.query_one('SELECT COUNT(*) AS n FROM dining_tables WHERE store_id=?', (TEST_STORE_ID,))['n']
    payload = {'requestId': 'concurrent_test_123', 'action': 'examples'}
    def send(_):
        return client.post('/api/v1/merchant/test-tools/operations', headers=tester, json=payload)
    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(send, range(4)))
    assert all(response.status_code == 200 for response in responses)
    assert all(response.json() == responses[0].json() for response in responses)
    after = db.query_one('SELECT COUNT(*) AS n FROM dining_tables WHERE store_id=?', (TEST_STORE_ID,))['n']
    assert after == before + 1


def test_reset_failure_rolls_back_and_can_be_retried(client, monkeypatch):
    from somnia.routers import tester_tools
    tester = headers(login(client, 'test', 'test123?'))
    before = db.query_one('SELECT COUNT(*) AS n FROM dishes WHERE store_id=?', (TEST_STORE_ID,))['n']
    original = tester_tools.examples
    def fail(*args):
        raise RuntimeError('simulated reset failure')
    monkeypatch.setattr(tester_tools, 'examples', fail)
    body = {'requestId': 'reset_failure_123', 'action': 'reset'}
    with pytest.raises(RuntimeError):
        client.post('/api/v1/merchant/test-tools/operations', headers=tester, json=body)
    assert db.query_one('SELECT COUNT(*) AS n FROM dishes WHERE store_id=?', (TEST_STORE_ID,))['n'] == before
    assert db.query_one('SELECT * FROM tester_operations WHERE request_id=?', (body['requestId'],)) is None
    monkeypatch.setattr(tester_tools, 'examples', original)
    assert client.post('/api/v1/merchant/test-tools/operations', headers=tester, json=body).status_code == 200


def test_tools_accept_detailed_parameters(client):
    tester = headers(login(client, 'test', 'test123?'))
    manager = headers(login(client, 'manager', 'manager123'))
    url = '/api/v1/merchant/test-tools/operations'
    categories = client.get('/api/v1/merchant/categories', headers=tester).json()['data']['list']
    existing_category = categories[0]['name']
    tables_before = client.get('/api/v1/merchant/tables', headers=tester).json()['data']['list']
    first_table_id = tables_before[0]['id']
    examples_body = {
        'requestId': 'detailed_examples_123', 'action': 'examples',
        'params': {'dishName': '烤串测试', 'dishPriceCents': 800, 'dishCategory': existing_category,
                   'dishOnSale': False, 'dishCount': 2, 'tableName': '包间', 'tableSeats': 6, 'tableCount': 2},
    }
    result = client.post(url, headers=tester, json=examples_body)
    assert result.status_code == 200, result.text
    dishes = client.get('/api/v1/merchant/dishes', headers=tester).json()['data']['list']
    created = [d for d in dishes if d['name'].startswith('烤串测试')]
    assert len(created) == 2 and all(d['status'] == 'off' and d['price'] == 800 for d in created)
    assert all(d['categoryId'] == categories[0]['id'] for d in created)
    tables = client.get('/api/v1/merchant/tables', headers=tester).json()['data']['list']
    new_tables = [t for t in tables if t['name'].startswith('包间')]
    assert [t['name'] for t in new_tables] == ['包间 1', '包间 2'] and all(t['seats'] == 6 for t in new_tables)
    chosen_table = new_tables[0]['id']
    dish_a, dish_b = created[0]['id'], created[1]['id']
    dish_b_price = created[1]['price']
    orders_body = {
        'requestId': 'detailed_orders_123', 'action': 'orders',
        'params': {
            'tableId': chosen_table,
            'items': [
                {'dishId': dish_a, 'quantity': 3, 'priceCents': 500},
                {'dishId': dish_b, 'quantity': 2},
            ],
            'statuses': [{'status': 'pending_accept', 'count': 2}, {'status': 'completed', 'count': 1}],
            'note': '自定义备注',
        },
    }
    orders_result = client.post(url, headers=tester, json=orders_body)
    assert orders_result.status_code == 200, orders_result.text
    orders = client.get('/api/v1/merchant/orders', headers=tester).json()['data']
    assert orders['total'] == 3
    by_status = {}
    for order in orders['list']:
        by_status.setdefault(order['status'], []).append(order)
    assert sorted(len(v) for v in by_status.values()) == [1, 2]
    sample = by_status['completed'][0]
    detail = client.get('/api/v1/merchant/orders/' + sample['orderId'], headers=tester).json()['data']
    assert detail['note'] == '自定义备注'
    assert detail['tableId'] == chosen_table
    assert detail['amount'] == {'total': 3 * 500 + 2 * dish_b_price, 'itemCount': 5}
    items = {item['dishId']: item for item in detail['items']}
    assert items[dish_a]['price'] == 500 and items[dish_a]['quantity'] == 3 and items[dish_a]['subtotal'] == 1500
    assert items[dish_b]['price'] == dish_b_price and items[dish_b]['subtotal'] == 2 * dish_b_price
    # 快照金额与菜单价不一致：菜单价仍是 800 分。
    assert dish_b_price == 800
    call_body = {'requestId': 'detailed_calls_123', 'action': 'call',
                 'params': {'kind': 'bill', 'note': '测试账单呼叫', 'callCount': 2}}
    result = client.post(url, headers=tester, json=call_body)
    assert result.status_code == 200, result.text
    calls = client.get('/api/v1/merchant/service-calls', headers=tester).json()['data']['list']
    assert len(calls) == 2 and all(c['kind'] == 'bill' and c['note'] == '测试账单呼叫' and c['status'] == 'pending' for c in calls)
    # 同请求编号换参数重放：返回历史结果、忽略新参数且不产生新数据。
    replay = client.post(url, headers=tester, json={
        'requestId': 'detailed_orders_123', 'action': 'orders',
        'params': {'items': [{'dishId': dish_a, 'quantity': 9}], 'note': '不该生效'},
    })
    assert replay.status_code == 200 and replay.json() == orders_result.json()
    assert client.get('/api/v1/merchant/orders', headers=tester).json()['data']['total'] == 3
    assert client.get('/api/v1/merchant/orders', headers=manager).json()['data']['total'] == 0


def test_tools_default_parameters_match_legacy_behavior(client):
    tester = headers(login(client, 'test', 'test123?'))
    url = '/api/v1/merchant/test-tools/operations'
    dishes_before = client.get('/api/v1/merchant/dishes', headers=tester).json()['data']['list']
    tables_before = client.get('/api/v1/merchant/tables', headers=tester).json()['data']['list']
    assert client.post(url, headers=tester, json={'requestId': 'default_examples_1', 'action': 'examples'}).status_code == 200
    dishes = client.get('/api/v1/merchant/dishes', headers=tester).json()['data']['list']
    new_dishes = [d for d in dishes if d not in dishes_before]
    assert len(new_dishes) == 1 and new_dishes[0]['name'] == '测试菜品' and new_dishes[0]['price'] == 1200 and new_dishes[0]['status'] == 'on'
    tables = client.get('/api/v1/merchant/tables', headers=tester).json()['data']['list']
    new_tables = [t for t in tables if t not in tables_before]
    assert len(new_tables) == 1 and new_tables[0]['seats'] == 4
    assert client.post(url, headers=tester, json={'requestId': 'default_orders_1', 'action': 'orders'}).status_code == 200
    orders = client.get('/api/v1/merchant/orders', headers=tester).json()['data']
    assert orders['total'] == 4
    assert {order['status'] for order in orders['list']} == {'pending_accept', 'cooking', 'completed', 'cancelled'}
    for order in orders['list']:
        detail = client.get('/api/v1/merchant/orders/' + order['orderId'], headers=tester).json()['data']
        assert detail['note'] == '测试订单' and detail['amount']['itemCount'] == 1
    assert client.post(url, headers=tester, json={'requestId': 'default_call_1', 'action': 'call'}).status_code == 200
    calls = client.get('/api/v1/merchant/service-calls', headers=tester).json()['data']['list']
    assert len(calls) == 1 and calls[0]['kind'] == 'service' and calls[0]['note'] == '测试呼叫' and calls[0]['status'] == 'pending'


def test_tools_reject_invalid_parameters_without_partial_write(client):
    tester = headers(login(client, 'test', 'test123?'))
    url = '/api/v1/merchant/test-tools/operations'
    dishes = client.get('/api/v1/merchant/dishes', headers=tester).json()['data']['list']
    dish_id = dishes[0]['id']
    tables = client.get('/api/v1/merchant/tables', headers=tester).json()['data']['list']
    table_id = tables[0]['id']
    cases = [
        ({'requestId': 'bad_quantity_1', 'action': 'orders',
          'params': {'items': [{'dishId': dish_id, 'quantity': 0}]}}, 400),
        ({'requestId': 'bad_price_1', 'action': 'orders',
          'params': {'items': [{'dishId': dish_id, 'priceCents': -1}]}}, 400),
        ({'requestId': 'bad_price_2', 'action': 'orders',
          'params': {'items': [{'dishId': dish_id, 'priceCents': 10_000_001}]}}, 400),
        ({'requestId': 'bad_count_1', 'action': 'examples',
          'params': {'dishCount': 21}}, 400),
        ({'requestId': 'bad_count_2', 'action': 'call',
          'params': {'callCount': 0}}, 400),
        ({'requestId': 'bad_kind_1', 'action': 'call', 'params': {'kind': 'checkout'}}, 400),
        ({'requestId': 'bad_dup_dish_1', 'action': 'orders',
          'params': {'items': [{'dishId': dish_id}, {'dishId': dish_id}]}}, 400),
        ({'requestId': 'bad_dup_status_1', 'action': 'orders',
          'params': {'statuses': [{'status': 'cooking'}, {'status': 'cooking', 'count': 2}]}}, 400),
        ({'requestId': 'bad_missing_dish_1', 'action': 'orders',
          'params': {'items': [{'dishId': 'no_such_dish'}]}}, 404),
        ({'requestId': 'bad_missing_table_1', 'action': 'orders',
          'params': {'tableId': 'no_such_table'}}, 404),
    ]
    for body, expected in cases:
        response = client.post(url, headers=tester, json=body)
        assert response.status_code == expected, (body, response.text)
        assert response.json()['code'] in (4000, 4040), (body, response.text)
    assert db.query_one('SELECT COUNT(*) AS n FROM orders WHERE store_id=?', (TEST_STORE_ID,))['n'] == 0
    assert db.query_one('SELECT COUNT(*) AS n FROM dishes WHERE store_id=?', (TEST_STORE_ID,))['n'] == len(dishes)
    assert db.query_one('SELECT COUNT(*) AS n FROM dining_tables WHERE store_id=?', (TEST_STORE_ID,))['n'] == len(tables)
    assert db.query_one('SELECT COUNT(*) AS n FROM tester_operations WHERE request_id LIKE ?', ('bad_%',))['n'] == 0
    # 示例数据缺失时保留引导提示。
    db.execute('DELETE FROM dishes WHERE store_id=?', (TEST_STORE_ID,))
    response = client.post(url, headers=tester, json={'requestId': 'missing_examples_1', 'action': 'orders'})
    assert response.status_code == 409
    assert response.json()['message'] == '请先生成示例菜品和桌台'
    db.execute('DELETE FROM dining_tables WHERE store_id=?', (TEST_STORE_ID,))
    assert client.post(url, headers=tester, json={'requestId': 'restore_examples_1', 'action': 'examples'}).status_code == 200
    restored_dish = client.get('/api/v1/merchant/dishes', headers=tester).json()['data']['list'][0]['id']
    db.execute('DELETE FROM dining_tables WHERE store_id=?', (TEST_STORE_ID,))
    response = client.post(url, headers=tester, json={
        'requestId': 'missing_examples_2', 'action': 'orders',
        'params': {'items': [{'dishId': restored_dish, 'quantity': 1}]}})
    assert response.status_code == 409
    assert response.json()['message'] == '请先生成示例菜品和桌台'
    # 普通商家同样受参数校验约束且看不到测试门店数据。
    manager = headers(login(client, 'manager', 'manager123'))
    assert client.post(url, headers=manager, json={'requestId': 'bad_manager_1', 'action': 'orders',
                                                   'params': {'items': [{'dishId': dish_id}]}}).status_code == 403

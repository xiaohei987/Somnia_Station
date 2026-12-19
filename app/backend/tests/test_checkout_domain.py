import sqlite3
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from somnia import checkout, db
from somnia.errors import ApiError
from somnia.main import app
from somnia.seed import seed


@pytest.fixture
def environment():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    seed()
    db.execute("UPDATE stores SET payment_mode='vmq'")
    with TestClient(app) as client:
        token = client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
        customer = {'Authorization': 'Bearer ' + token}
        call = client.post('/api/v1/service-calls', headers=customer, json={'kind': 'bill'}).json()['data']
        yield client, customer, call
    db._conn.close()
    db._conn = previous


def _order(client, customer, number):
    response = client.post('/api/v1/orders', headers=customer, json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}], 'clientOrderNo': number})
    assert response.status_code == 200, response.text
    return response.json()['data']


def test_frozen_snapshot_idempotency_and_manager_confirmation(environment):
    client, customer, call = environment
    first = _order(client, customer, 'one')
    second = _order(client, customer, 'two')
    manager = db.query_one("SELECT * FROM staff WHERE role='manager'")
    with ThreadPoolExecutor(max_workers=2) as pool:
        reservations = list(pool.map(lambda _: checkout.reserve('s01', call['id'], 'account', 1, manager['id']), range(2)))
    assert reservations[0]['id'] == reservations[1]['id']
    reservation = reservations[0]
    assert reservation['total_cents'] == first['amount']['total'] + second['amount']['total']
    third = _order(client, customer, 'three')
    assert db.query_one('SELECT COUNT(*) AS n FROM checkout_orders WHERE checkout_id=?', (reservation['id'],))['n'] == 2
    assert client.post('/api/v1/orders/' + first['orderId'] + '/cancel', headers=customer).status_code == 409
    db.execute("UPDATE table_checkouts SET state='waiting' WHERE id=?", (reservation['id'],))
    # 变更 013：确认到账一键化，原因空白时记默认文案「商家手动核对到账」。
    defaulted = checkout.confirm_manual('s01', reservation['id'], manager['id'], '  ')
    assert defaulted['state'] == 'paid' and defaulted['amount_reserved'] == 1
    result = checkout.confirm_manual('s01', reservation['id'], manager['id'], '已核对到账')
    assert result['state'] == 'paid' and result['paid_at'] == defaulted['paid_at']
    assert checkout.confirm_manual('s01', reservation['id'], manager['id'], '重试')['paid_at'] == result['paid_at']
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (first['orderId'],))['paid_at']
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (third['orderId'],))['paid_at'] is None
    assert db.query_one('SELECT customer_cleared_at FROM orders WHERE id=?', (third['orderId'],))['customer_cleared_at'] is None
    assert db.query_one('SELECT status FROM service_calls WHERE id=?', (call['id'],))['status'] == 'resolved'
    assert db.query_one('SELECT status FROM dining_tables WHERE id=?', (reservation['table_id'],))['status'] == 'dining'
    assert db.query_one("SELECT COUNT(*) AS n FROM checkout_audit WHERE event='confirmed_manual'")['n'] == 1


def test_vmq_accept_does_not_mark_paid_and_legacy_unchanged(environment):
    client, customer, _ = environment
    order = _order(client, customer, 'vmq')
    from somnia.domain import transition_order
    assert transition_order(order['orderId'], 'accept', 'staff')['paidAt'] is None
    db.execute("UPDATE stores SET payment_mode='offline'")
    legacy = _order(client, customer, 'legacy')
    assert transition_order(legacy['orderId'], 'accept', 'staff')['paidAt'] is not None


def test_snapshot_excludes_cancelled_and_already_paid_orders(environment):
    client, customer, call = environment
    cancelled = _order(client, customer, 'cancelled')
    paid = _order(client, customer, 'paid')
    unpaid = _order(client, customer, 'unpaid')
    assert client.post('/api/v1/orders/' + cancelled['orderId'] + '/cancel', headers=customer).status_code == 200
    db.execute("UPDATE orders SET paid_at='2026-01-01T00:00:00Z' WHERE id=?", (paid['orderId'],))
    result = checkout.reserve('s01', call['id'], 'account', 1, 'staff')
    snapshot = db.query_all('SELECT order_id FROM checkout_orders WHERE checkout_id=?', (result['id'],))
    assert [row['order_id'] for row in snapshot] == [unpaid['orderId']]
    assert result['total_cents'] == unpaid['amount']['total']


def _callback(reservation, key='secret', amount=None):
    from somnia.vmq_protocol import cents_to_yuan
    price = cents_to_yuan(reservation['total_cents'])
    fields = {'payId': reservation['id'], 'param': reservation['id'], 'type': str(reservation['channel']), 'price': price, 'reallyPrice': amount or price}
    fields['sign'] = hashlib.md5((''.join(fields.values()) + key).encode()).hexdigest()
    return fields


def test_callback_and_manual_race_never_double_posts(environment):
    client, customer, call = environment
    order = _order(client, customer, 'race')
    manager = db.query_one("SELECT * FROM staff WHERE role='manager'")
    result = checkout.reserve('s01', call['id'], 'account', 1, manager['id'])
    db.execute("UPDATE table_checkouts SET state='waiting' WHERE id=?", (result['id'],))
    fields = _callback(result)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(checkout.process_callback, 's01', fields, 'secret', True), pool.submit(checkout.confirm_manual, 's01', result['id'], manager['id'], '确认到账')]
        for future in futures:
            future.result()
    assert db.query_one("SELECT COUNT(*) AS n FROM checkout_audit WHERE event LIKE 'confirmed_%'")['n'] == 1
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at']
    final = db.query_one('SELECT * FROM table_checkouts WHERE id=?', (result['id'],))
    assert final['amount_reserved'] == (1 if final['confirmation_source'] == 'manual' else 0)


def test_callback_mismatch_quarantines_and_invalid_signature_never_pays(environment):
    client, customer, call = environment
    order = _order(client, customer, 'mismatch')
    result = checkout.reserve('s01', call['id'], 'account', 1, 'staff')
    db.execute("UPDATE table_checkouts SET state='waiting' WHERE id=?", (result['id'],))
    fields = _callback(result)
    fields['sign'] = '0' * 32
    assert not checkout.process_callback('s01', fields, 'secret')
    assert db.query_one('SELECT state FROM table_checkouts WHERE id=?', (result['id'],))['state'] == 'waiting'
    assert not checkout.process_callback('s01', _callback(result, amount='0.01'), 'secret')
    assert db.query_one('SELECT state FROM table_checkouts WHERE id=?', (result['id'],))['state'] == 'review'
    assert not checkout.process_callback('s01', _callback(result), 'secret')
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at'] is None
    assert db.query_one('SELECT COUNT(*) AS n FROM checkout_incidents')['n'] == 3


def test_signed_unexpected_channel_and_unknown_checkout_are_recorded(environment):
    client, customer, call = environment
    order = _order(client, customer, 'wrong-channel')
    result = checkout.reserve('s01', call['id'], 'account', 1, 'staff')
    db.execute("UPDATE table_checkouts SET state='waiting' WHERE id=?", (result['id'],))
    fields = _callback(result)
    fields['type'] = '2'
    fields['sign'] = hashlib.md5((''.join(fields[k] for k in ('payId', 'param', 'type', 'price', 'reallyPrice')) + 'secret').encode()).hexdigest()
    assert not checkout.process_callback('s01', fields, 'secret', True)
    assert db.query_one('SELECT state FROM table_checkouts WHERE id=?', (result['id'],))['state'] == 'review'
    assert db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at'] is None
    unknown = _callback(dict(result, id='co_missing'))
    assert not checkout.process_callback('s01', unknown, 'secret', True)
    assert db.query_one("SELECT COUNT(*) AS n FROM checkout_incidents WHERE kind='unknown_checkout'")['n'] == 1


def test_same_channel_and_amount_stays_reserved_after_manual_confirmation(environment):
    client, customer, call = environment
    _order(client, customer, 'first')
    manager = db.query_one("SELECT * FROM staff WHERE role='manager'")
    first = checkout.reserve('s01', call['id'], 'shared-account', 1, manager['id'])
    db.execute("UPDATE table_checkouts SET state='waiting' WHERE id=?", (first['id'],))
    checkout.confirm_manual('s01', first['id'], manager['id'], '核对到账')
    token = client.post('/api/v1/sessions', json={'tableCode': 't-d4e5f6'}).json()['data']['tableToken']
    other = {'Authorization': 'Bearer ' + token}
    _order(client, other, 'second')
    other_call = client.post('/api/v1/service-calls', headers=other, json={'kind': 'bill'}).json()['data']
    with pytest.raises(ApiError) as error:
        checkout.reserve('s01', other_call['id'], 'shared-account', 1, manager['id'])
    assert error.value.code == 1006
    assert checkout.reserve('s01', other_call['id'], 'shared-account', 2, manager['id'])['id'] != first['id']


@pytest.mark.parametrize('mismatch', [False, True])
def test_creation_shows_code_only_for_original_amount(environment, mismatch):
    client, customer, call = environment
    _order(client, customer, 'created')
    reservation = checkout.reserve('s01', call['id'], 'account', 1, 'staff')
    from somnia.vmq_protocol import cents_to_yuan
    original = cents_to_yuan(reservation['total_cents'])
    response = {'payId': reservation['id'], 'orderId': 'remote-1', 'payType': 1, 'state': 0, 'isAuto': 1,
                'price': original, 'reallyPrice': '0.01' if mismatch else original, 'payUrl': 'wxp://example',
                'date': int(time.time() * 1000), 'timeOut': 5}
    result = checkout.record_creation('s01', reservation['id'], response)
    assert result['state'] == ('review' if mismatch else 'waiting')
    assert result['pay_url'] == (None if mismatch else 'wxp://example')
    assert result['amount_reserved'] == 1


def test_callback_before_create_response_never_later_shows_code(environment):
    client, customer, call = environment
    _order(client, customer, 'early')
    reservation = checkout.reserve('s01', call['id'], 'account', 1, 'staff')
    assert not checkout.process_callback('s01', _callback(reservation), 'secret')
    assert db.query_one('SELECT state FROM table_checkouts WHERE id=?', (reservation['id'],))['state'] == 'review'
    amount = cents_to_yuan_for_test(reservation['total_cents'])
    result = checkout.record_creation('s01', reservation['id'], {'payId': reservation['id'], 'orderId': 'remote', 'payType': 1,
        'state': 0, 'isAuto': 1, 'price': amount, 'reallyPrice': amount, 'payUrl': 'wxp://code'})
    assert result['state'] == 'review' and result['pay_url'] is None
    assert result['external_order_id'] == 'remote'


def cents_to_yuan_for_test(amount):
    from somnia.vmq_protocol import cents_to_yuan
    return cents_to_yuan(amount)

"""2026-11-12 需求验收：

- 桌台释放 = 清空本桌本轮经营：未完结（未收款）堂食订单自动取消为 0，
  顾客端订单页全部清除不留记录；商家端桌台角标与统计口径不变。
- 结算确认到账（顾客支付=automatic / 店员手动确认=manual）后，
  顾客端当前所有订单全部清除，不留记录；商家端记录与统计保留。
"""
import hashlib
import os
import sqlite3
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from somnia import db
from somnia.main import app
from somnia.seed import seed
from somnia.vmq_protocol import cents_to_yuan


class FakeVmq:
    """与 test_checkout_api.py 相同的 Vmq 替身：模拟远端支付单状态。"""
    created = []
    remote_state = 1
    online = True

    def __init__(self, *_):
        pass

    def state(self):
        return {'state': '1' if self.online else '0', 'lastheart': str(int(time.time() * 1000))}

    def create(self, ident, channel, cents, notify):
        type(self).created.append(ident)
        pay_url = 'wxp://code' if channel == 1 else 'ali'
        return {'payId': ident, 'orderId': 'remote', 'payType': channel, 'price': cents_to_yuan(cents),
                'reallyPrice': cents_to_yuan(cents), 'payUrl': pay_url, 'isAuto': 1, 'state': 0,
                'date': int(time.time() * 1000), 'timeOut': 5}

    def order(self, ident):
        row = db.query_one('SELECT * FROM table_checkouts WHERE external_order_id=?', (ident,))
        price = cents_to_yuan(row['total_cents'])
        return {'payId': row['id'], 'orderId': ident, 'payType': row['channel'], 'price': price, 'reallyPrice': price,
                'state': type(self).remote_state}

    def close(self, ident):
        type(self).remote_state = -1


def _patch_vmq_client():
    return [
        patch('somnia.routers.merchant_checkout.VmqClient', FakeVmq),
        patch('somnia.routers.payment_listener.VmqClient', FakeVmq),
    ]


class ReleaseClearingTests(unittest.TestCase):
    """线下收款模式：释放桌台清除未完结订单并清空顾客端订单页。"""

    def setUp(self):
        self.original = db._conn
        db._conn = sqlite3.connect(':memory:', check_same_thread=False)
        db._conn.row_factory = sqlite3.Row
        db._conn.executescript(db.SCHEMA)
        seed()
        self.client = TestClient(app)
        login = self.client.post('/api/v1/auth/merchant/login', json={'username': 'manager', 'password': 'manager123'}).json()['data']
        self.merchant = {'Authorization': 'Bearer ' + login['accessToken']}

    def tearDown(self):
        self.client.close()
        db._conn.close()
        db._conn = self.original

    def _session(self, table_code='t-a1b2c3'):
        token = self.client.post('/api/v1/sessions', json={'tableCode': table_code}).json()['data']['tableToken']
        return {'Authorization': 'Bearer ' + token}

    def _order(self, customer, **extra):
        dish = db.query_one("SELECT id FROM dishes WHERE status='on' LIMIT 1")['id']
        payload = {'items': [{'dishId': dish, 'skuId': dish + '-bland', 'quantity': 1, 'confirmedPrice': 500}]}
        payload.update(extra)
        with patch('somnia.domain.is_store_open', return_value=True):
            response = self.client.post('/api/v1/orders', json=payload, headers=customer)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['data']

    def _table(self, table_id):
        rows = self.client.get('/api/v1/merchant/tables', headers=self.merchant).json()['data']['list']
        return next(row for row in rows if row['id'] == table_id)

    def test_release_cancels_unfinished_and_clears_customer_page(self):
        customer = self._session()
        paid = self._order(customer)
        pending = self._order(customer)
        table = db.query_one("SELECT * FROM dining_tables WHERE table_code='t-a1b2c3'")
        self.assertEqual(self.client.post('/api/v1/merchant/orders/%s/accept' % paid['orderId'], headers=self.merchant).status_code, 200)
        self.assertEqual(self.client.post('/api/v1/merchant/orders/%s/complete' % paid['orderId'], headers=self.merchant).status_code, 200)
        self.assertEqual(self._table(table['id'])['openOrderCount'], 1)

        result = self.client.post('/api/v1/merchant/tables/%s/release' % table['id'], headers=self.merchant)
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()['data']
        # 未完结清除为 0：未收款的待接单订单自动取消；已收款的完成订单不动
        self.assertEqual(data['releaseCleanup'], {'cancelled': 1, 'cleared': 2})
        self.assertEqual(data['status'], 'free')
        self.assertEqual(self._table(table['id'])['openOrderCount'], 0)
        self.assertEqual(db.query_one('SELECT status FROM orders WHERE id=?', (paid['orderId'],))['status'], 'completed')
        self.assertEqual(db.query_one('SELECT status FROM orders WHERE id=?', (pending['orderId'],))['status'], 'cancelled')
        self.assertIn('释放桌台', db.query_one('SELECT reject_reason FROM orders WHERE id=?', (pending['orderId'],))['reject_reason'])

        # 顾客端订单页全部清除不留记录
        listing = self.client.get('/api/v1/orders', headers=customer).json()['data']
        self.assertEqual((listing['total'], listing['list']), (0, []))

        # 商家端记录保留（完成与自动取消的订单均在近两天列表可见）
        merchant_list = self.client.get('/api/v1/merchant/orders', headers=self.merchant).json()['data']
        statuses = {row['orderId']: row['status'] for row in merchant_list['list']}
        self.assertEqual(statuses.get(paid['orderId']), 'completed')
        self.assertEqual(statuses.get(pending['orderId']), 'cancelled')

        # 统计口径不变：已收款订单仍计营收
        summary = self.client.get('/api/v1/merchant/stats/summary', headers=self.merchant).json()['data']
        self.assertEqual(summary['revenue'], paid['amount']['total'])

        # 释放后重新下单：新订单正常展示（不受清除标记影响）
        fresh = self._order(customer)
        listing = self.client.get('/api/v1/orders', headers=customer).json()['data']
        self.assertEqual([row['orderId'] for row in listing['list']], [fresh['orderId']])

    def test_last_cancel_or_rejection_frees_table(self):
        customer = self._session()
        first, second = self._order(customer), self._order(customer)
        table = db.query_one("SELECT id FROM dining_tables WHERE table_code='t-a1b2c3'")
        assert self.client.post('/api/v1/orders/' + first['orderId'] + '/cancel', headers=customer).status_code == 200
        assert self._table(table['id'])['status'] == 'dining'
        assert self.client.post('/api/v1/merchant/orders/' + second['orderId'] + '/reject',
                                headers=self.merchant, json={'reason': '售罄'}).status_code == 200
        current = self._table(table['id'])
        assert current['status'] == 'free' and current['currentDiners'] is None

    def test_release_without_orders_is_noop_and_repeatable(self):
        customer = self._session()
        table = db.query_one("SELECT * FROM dining_tables WHERE table_code='t-a1b2c3'")
        db.execute("UPDATE dining_tables SET status='dining',current_diners=3 WHERE id=?", (table['id'],))
        result = self.client.post('/api/v1/merchant/tables/%s/release' % table['id'], headers=self.merchant)
        self.assertEqual(result.json()['data']['status'], 'free')
        self.assertIsNone(result.json()['data']['currentDiners'])
        self.assertEqual(result.json()['data']['releaseCleanup'], {'cancelled': 0, 'cleared': 0})
        result = self.client.post('/api/v1/merchant/tables/%s/release' % table['id'], headers=self.merchant)
        self.assertEqual(result.json()['data']['releaseCleanup'], {'cancelled': 0, 'cleared': 0})
        self.assertEqual(self.client.get('/api/v1/orders', headers=customer).json()['data']['list'], [])

    def test_release_clears_takeaway_orders_from_customer_page_too(self):
        customer = self._session()
        takeaway = self._order(customer, diningType='takeaway')
        table = db.query_one("SELECT * FROM dining_tables WHERE table_code='t-a1b2c3'")
        result = self.client.post('/api/v1/merchant/tables/%s/release' % table['id'], headers=self.merchant)
        # 打包单不占用桌台、不参与未完结口径，但顾客端页面同样全部清除
        self.assertEqual(result.json()['data']['releaseCleanup'], {'cancelled': 0, 'cleared': 1})
        self.assertEqual(self.client.get('/api/v1/orders', headers=customer).json()['data']['list'], [])
        self.assertEqual(db.query_one('SELECT status FROM orders WHERE id=?', (takeaway['orderId'],))['status'], 'pending_accept')


class SettlementClearingTests(unittest.TestCase):
    """vmq 桌台结算：确认到账后清空顾客端当前所有订单。"""

    def setUp(self):
        self.original = db._conn
        db._conn = sqlite3.connect(':memory:', check_same_thread=False)
        db._conn.row_factory = sqlite3.Row
        from somnia import payment_listener_inbox
        from somnia.routers import payment_listener
        db._conn.executescript(db.SCHEMA + payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
        seed()
        self.env_patch = patch.dict(os.environ, {
            # 部署环境变量与 vmq_settings 行一致（_trusted_channel 逐字段比对）
            'SOMNIA_VMQ_STORE_ID': 's01', 'SOMNIA_VMQ_BASE_URL': 'http://vmq.local',
            'SOMNIA_VMQ_CALLBACK_BASE_URL': 'http://somnia.local', 'SOMNIA_VMQ_ACCOUNT_ID': 'pilot',
            'SOMNIA_VMQ_SECRET': 'private-key', 'SOMNIA_VMQ_ADMIN_USER': 'admin', 'SOMNIA_VMQ_ADMIN_PASSWORD': 'password',
            'SOMNIA_VMQ_WECHAT_SHA256': hashlib.sha256(b'wxp://code').hexdigest(),
            'SOMNIA_VMQ_ALIPAY_SHA256': hashlib.sha256(b'ali').hexdigest(),
        })
        self.env_patch.start()
        self.client = TestClient(app)
        login = self.client.post('/api/v1/auth/merchant/login', json={'username': 'manager', 'password': 'manager123'}).json()['data']
        self.merchant = {'Authorization': 'Bearer ' + login['accessToken']}
        db.execute("INSERT INTO payment_listener_devices (store_id,device_id,token_hash,paired_at,paired_by,last_heartbeat,vmq_heartbeat,connected)"
                   " VALUES ('s01','dev','hash',?,'manager',?,?,1)", (self._now(), self._now(), self._now()))
        db.execute("INSERT OR REPLACE INTO vmq_settings (store_id,base_url,callback_base_url,account_id,secret,wechat_enabled,alipay_enabled,wechat_verified,wechat_digest,alipay_verified,alipay_digest,updated_at)"
                   " VALUES ('s01','http://vmq.local','http://somnia.local','pilot','private-key',1,1,1,?,1,?,?)",
                   (hashlib.sha256(b'wxp://code').hexdigest(), hashlib.sha256(b'ali').hexdigest(), self._now()))
        db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
        for patcher in _patch_vmq_client():
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.client.close()
        db._conn.close()
        db._conn = self.original
        self.env_patch.stop()

    @staticmethod
    def _now():
        from somnia.utils import now_iso
        return now_iso()

    def _session(self, table_code):
        token = self.client.post('/api/v1/sessions', json={'tableCode': table_code}).json()['data']['tableToken']
        return {'Authorization': 'Bearer ' + token}

    def _order(self, customer):
        with patch('somnia.domain.is_store_open', return_value=True):
            response = self.client.post('/api/v1/orders', headers=customer,
                                        json={'items': [{'dishId': 'd3001', 'skuId': 'd3001-bland', 'quantity': 1, 'confirmedPrice': 500}]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['data']

    def _signed_callback(self, checkout):
        amount = cents_to_yuan(checkout['totalCents'])
        fields = {'payId': checkout['id'], 'param': checkout['id'], 'type': str(checkout['channel']),
                  'price': amount, 'reallyPrice': amount}
        # Vmq 回调协议固定使用 MD5 签名（见 vmq_protocol.verify_callback / test_checkout_api.py）
        fields['sign'] = hashlib.md5((''.join(fields.values()) + 'private-key').encode()).hexdigest()
        return fields

    def test_customer_payment_clears_all_customer_orders(self):
        customer = self._session('t-a1b2c3')
        order = self._order(customer)
        extra = self._order(customer)  # 未单独结算的订单同样被清除（顾客端当前所有订单）
        table = db.query_one("SELECT * FROM dining_tables WHERE table_code='t-a1b2c3'")
        preview = self.client.get('/api/v1/merchant/tables/%s/checkout' % table['id'], headers=self.merchant).json()['data']
        self.assertEqual(preview['totalCents'], order['amount']['total'] + extra['amount']['total'])
        checkout = self.client.post('/api/v1/merchant/tables/%s/checkout' % table['id'],
                                    headers=self.merchant, json={'channel': 1}).json()['data']
        self.assertEqual(checkout['state'], 'waiting')
        self.assertEqual(checkout['totalCents'], preview['totalCents'])
        FakeVmq.remote_state = 1
        fields = self._signed_callback(checkout)
        self.assertEqual(self.client.get('/api/v1/vmq/notify/s01', params=fields).text, 'success')
        self.assertIsNotNone(db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at'])
        # 顾客端当前所有订单清除为 0，不留记录
        listing = self.client.get('/api/v1/orders', headers=customer).json()['data']
        self.assertEqual((listing['total'], listing['list']), (0, []))
        # 商家端记录与收款统计不变
        merchant_list = self.client.get('/api/v1/merchant/orders', headers=self.merchant).json()['data']
        statuses = {row['orderId']: row['status'] for row in merchant_list['list']}
        self.assertEqual(statuses.get(order['orderId']), 'pending_accept')
        summary = self.client.get('/api/v1/merchant/stats/summary', headers=self.merchant).json()['data']
        self.assertEqual(summary['revenue'], checkout['totalCents'])

    def test_manual_confirm_clears_all_customer_orders(self):
        customer = self._session('t-d4e5f6')
        order = self._order(customer)
        table = db.query_one("SELECT * FROM dining_tables WHERE table_code='t-d4e5f6'")
        checkout = self.client.post('/api/v1/merchant/tables/%s/checkout' % table['id'],
                                    headers=self.merchant, json={'channel': 2}).json()['data']
        self.assertEqual(checkout['state'], 'waiting')
        result = self.client.post('/api/v1/merchant/checkouts/%s/confirm' % checkout['id'],
                                  headers=self.merchant, json={'reason': '已到店核对现金收款'}).json()['data']
        self.assertEqual(result['state'], 'paid')
        self.assertEqual(result['confirmationSource'], 'manual')
        self.assertIsNotNone(db.query_one('SELECT paid_at FROM orders WHERE id=?', (order['orderId'],))['paid_at'])
        listing = self.client.get('/api/v1/orders', headers=customer).json()['data']
        self.assertEqual((listing['total'], listing['list']), (0, []))
        summary = self.client.get('/api/v1/merchant/stats/summary', headers=self.merchant).json()['data']
        self.assertEqual(summary['revenue'], checkout['totalCents'])


if __name__ == '__main__':
    unittest.main()

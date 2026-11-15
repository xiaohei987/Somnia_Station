"""真实接口验证打包订单、商家展示所需字段与桌台状态隔离。"""
import sqlite3
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from somnia import db
from somnia.main import app
from somnia.seed import seed


class TakeawayTests(unittest.TestCase):
    def setUp(self):
        self.original = db._conn
        db._conn = sqlite3.connect(':memory:', check_same_thread=False)
        db._conn.row_factory = sqlite3.Row
        db._conn.executescript(db.SCHEMA)
        seed()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        db._conn.close()
        db._conn = self.original

    @patch('somnia.domain.is_store_open', return_value=True)
    def test_takeaway_and_dine_in(self, _):
        table = db.query_one('SELECT * FROM dining_tables WHERE table_code=?', ('t-a1b2c3',))
        db.execute("UPDATE dining_tables SET status='free' WHERE id=?", (table['id'],))
        token = self.client.post('/api/v1/sessions', json={'tableCode': table['table_code']}).json()['data']['tableToken']
        customer = {'Authorization': 'Bearer ' + token}
        dish = db.query_one("SELECT id FROM dishes WHERE status='on' LIMIT 1")['id']
        # 种子菜品全部带必选辣度规格（ADR-0004 D8），下单需带 skuId。
        payload = {'items': [{'dishId': dish, 'skuId': dish + '-bland', 'quantity': 1, 'confirmedPrice': 500}], 'diningType': 'takeaway'}
        response = self.client.post('/api/v1/orders', json=payload, headers=customer)
        self.assertEqual(response.status_code, 200, response.text)
        order = response.json()['data']
        self.assertEqual(order['diningType'], 'takeaway')
        self.assertRegex(order['pickupNo'], r'^P-\d+$')
        self.assertNotIn('table', order)
        self.assertEqual(db.query_one('SELECT status FROM dining_tables WHERE id=?', (table['id'],))['status'], 'free')
        self.assertEqual(self.client.get('/api/v1/orders/' + order['orderId'], headers=customer).json()['data']['pickupNo'], order['pickupNo'])
        second = self.client.post('/api/v1/orders', json=payload, headers=customer).json()['data']
        self.assertNotEqual(second['pickupNo'], order['pickupNo'])
        login = self.client.post('/api/v1/auth/merchant/login', json={'username': 'manager', 'password': 'manager123'}).json()['data']
        merchant = {'Authorization': 'Bearer ' + login['accessToken']}
        merchant_order = self.client.get('/api/v1/merchant/orders/' + order['orderId'], headers=merchant).json()['data']
        self.assertEqual((merchant_order['diningType'], merchant_order['pickupNo']), ('takeaway', order['pickupNo']))
        dine_in = self.client.post('/api/v1/orders', json={'items': payload['items'], 'diners': 99}, headers=customer)
        self.assertEqual(dine_in.status_code, 200, dine_in.text)
        self.assertEqual(db.query_one('SELECT status FROM dining_tables WHERE id=?', (table['id'],))['status'], 'dining')

    @patch('somnia.domain.is_store_open', return_value=True)
    def test_spec_configuration_pricing_and_snapshot(self, _):
        login = self.client.post('/api/v1/auth/merchant/login', json={'username': 'manager', 'password': 'manager123'}).json()['data']
        merchant = {'Authorization': 'Bearer ' + login['accessToken']}
        token = self.client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
        customer = {'Authorization': 'Bearer ' + token}
        category = db.query_one('SELECT id FROM categories LIMIT 1')['id']
        config = {
            'name': '规格鱼', 'categoryId': category, 'price': 5800,
            'specs': [
                {'groupId': 'g1', 'name': '辣度', 'required': True, 'options': [
                    {'id': 'mild', 'name': '微辣', 'priceDelta': 0},
                    {'id': 'hot', 'name': '中辣', 'priceDelta': 0}]},
                {'groupId': 'g2', 'name': '份量', 'required': True, 'options': [
                    {'id': 'small', 'name': '小份', 'priceDelta': 0},
                    {'id': 'large', 'name': '大份', 'priceDelta': 500}]},
            ],
            'skus': [
                {'skuId': 'mild-small', 'optionIds': ['mild', 'small']},
                {'skuId': 'hot-large', 'optionIds': ['hot', 'large']},
            ],
        }
        created = self.client.post('/api/v1/merchant/dishes', json=config, headers=merchant)
        self.assertEqual(created.status_code, 200, created.text)
        dish = created.json()['data']
        menu = self.client.get('/api/v1/menu', headers=customer).json()['data']['categories']
        shown = next(d for c in menu for d in c['dishes'] if d['id'] == dish['id'])
        self.assertEqual(shown['skus'][1]['price'], 6300)
        items = [{'dishId': dish['id'], 'skuId': 'mild-small', 'quantity': 1, 'confirmedPrice': 5800},
                 {'dishId': dish['id'], 'skuId': 'hot-large', 'quantity': 2, 'confirmedPrice': 6300}]
        response = self.client.post('/api/v1/orders', json={'items': items}, headers=customer)
        self.assertEqual(response.status_code, 200, response.text)
        order = response.json()['data']
        self.assertEqual(order['amount']['total'], 18400)
        self.assertEqual([x['skuId'] for x in order['items']], ['mild-small', 'hot-large'])
        self.assertEqual(order['items'][1]['specs'], ['中辣', '大份'])
        invalid_price_change = self.client.put('/api/v1/merchant/dishes/' + dish['id'],
                                               json={'price': 6000}, headers=merchant)
        self.assertEqual(invalid_price_change.status_code, 400)
        changed_combo = [{'skuId': 'mild-small', 'optionIds': ['hot', 'large']}]
        invalid_reuse = self.client.put('/api/v1/merchant/dishes/' + dish['id'],
            json={'specs': config['specs'], 'skus': changed_combo}, headers=merchant)
        self.assertEqual(invalid_reuse.status_code, 400)
        updated = self.client.put('/api/v1/merchant/dishes/' + dish['id'],
                                  json={'specs': config['specs'], 'skus': config['skus'][:1]}, headers=merchant)
        self.assertEqual(updated.status_code, 200, updated.text)
        old = self.client.get('/api/v1/orders/' + order['orderId'], headers=customer).json()['data']
        self.assertEqual(old['items'][1]['specs'], ['中辣', '大份'])
        failed = self.client.post('/api/v1/orders', json={'items': items}, headers=customer)
        self.assertEqual((failed.status_code, failed.json()['code']), (409, 1005))
        missing = self.client.post('/api/v1/orders', json={'items': [{'dishId': dish['id'], 'quantity': 1}]}, headers=customer)
        self.assertEqual((missing.status_code, missing.json()['code']), (409, 1005))

    @patch('somnia.domain.is_store_open', return_value=True)
    def test_expired_session_renews_without_losing_order_isolation(self, _):
        response = self.client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'})
        token = response.json()['data']['tableToken']
        headers = {'Authorization': 'Bearer ' + token}
        dish = db.query_one("SELECT id FROM dishes WHERE status='on' LIMIT 1")['id']
        order = self.client.post('/api/v1/orders', json={'items': [{'dishId': dish, 'skuId': dish + '-bland', 'quantity': 1, 'confirmedPrice': 500}]}, headers=headers).json()['data']
        db.execute("UPDATE table_sessions SET expires_at='2000-01-01T00:00:00Z' WHERE token=?", (token,))
        self.assertEqual(self.client.get('/api/v1/orders/' + order['orderId'], headers=headers).status_code, 401)
        renewed = self.client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3', 'previousToken': token})
        self.assertEqual(renewed.status_code, 200, renewed.text)
        self.assertEqual(renewed.json()['data']['tableToken'], token)
        self.assertEqual(self.client.get('/api/v1/orders/' + order['orderId'], headers=headers).status_code, 200)
        other = self.client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'}).json()['data']['tableToken']
        self.assertEqual(self.client.get('/api/v1/orders/' + order['orderId'], headers={'Authorization': 'Bearer ' + other}).status_code, 404)
        wrong_table = self.client.post('/api/v1/sessions', json={'tableCode': 't-d4e5f6', 'previousToken': token})
        self.assertEqual(wrong_table.status_code, 401)
        db.execute('UPDATE table_sessions SET revoked=1 WHERE token=?', (token,))
        self.assertEqual(self.client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3', 'previousToken': token}).status_code, 401)


if __name__ == '__main__':
    unittest.main()

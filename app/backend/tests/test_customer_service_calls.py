"""顾客呼叫服务的真实 HTTP 契约和跨会话冷却。"""
import sqlite3
import unittest

from fastapi.testclient import TestClient

from somnia import db
from somnia.main import app
from somnia.seed import seed


class CustomerServiceCallTests(unittest.TestCase):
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

    def test_cooldown_across_sessions_and_separate_bill(self):
        def session(table_code='t-a1b2c3'):
            response = self.client.post('/api/v1/sessions', json={'tableCode': table_code})
            self.assertEqual(response.status_code, 200)
            return {'Authorization': 'Bearer ' + response.json()['data']['tableToken']}

        first, second = session(), session()
        response = self.client.post('/api/v1/service-calls', json={'kind': 'service'}, headers=first)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['cooldownSeconds'], 60)
        response = self.client.post('/api/v1/service-calls', json={'kind': 'service'}, headers=second)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()['code'], 1007)
        response = self.client.post('/api/v1/service-calls', json={'kind': 'bill'}, headers=second)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['kind'], 'bill')
        # backend-0003：事件载荷携带 kind 与 checkoutRequired，商户端据此自动弹结算抽屉
        import json
        events = db.query_all("SELECT payload_json FROM events WHERE type='service_call.created' ORDER BY id")
        payloads = [json.loads(row['payload_json']) for row in events]
        self.assertEqual(payloads[0]['kind'], 'service')
        self.assertFalse(payloads[0]['checkoutRequired'])
        self.assertEqual(payloads[1]['kind'], 'bill')
        self.assertTrue(payloads[1]['callId'] and payloads[1]['tableId'])
        self.assertFalse(payloads[1]['checkoutRequired'])  # 到店付门店且无 vmq 单
        db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s01'")
        third = session('t-d4e5f6')  # 不同桌台，避免同桌 60 秒结账呼叫冷却
        response = self.client.post('/api/v1/service-calls', json={'kind': 'bill'}, headers=third)
        self.assertEqual(response.status_code, 200)
        payload = json.loads(db.query_one("SELECT payload_json FROM events WHERE type='service_call.created' ORDER BY id DESC LIMIT 1")['payload_json'])
        self.assertTrue(payload['checkoutRequired'])


if __name__ == '__main__':
    unittest.main()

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
        def session():
            response = self.client.post('/api/v1/sessions', json={'tableCode': 't-a1b2c3'})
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


if __name__ == '__main__':
    unittest.main()

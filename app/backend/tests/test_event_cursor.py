import sqlite3
import unittest
from datetime import timedelta
from unittest.mock import patch
from somnia import domain
from somnia.routers import merchant_orders
from somnia.utils import iso, local_now


class EventCursorTests(unittest.TestCase):
    def test_cursor_stops_at_last_returned_event(self):
        rows = [{'id': n, 'type': 'order.created', 'order_id': str(n),
                 'payload_json': '{}', 'created_at': 'now'} for n in range(1, 151)]
        def query(_sql, params):
            _, since, limit = params
            return [row for row in rows if row['id'] > since][:limit]
        with patch.object(domain.db, 'query_all', side_effect=query):
            first, cursor = domain.list_events('store', 0)
            self.assertEqual((len(first), cursor), (100, 100))
            second, cursor = domain.list_events('store', cursor)
            self.assertEqual((len(second), cursor), (50, 150))
            empty, cursor = domain.list_events('store', cursor)
            self.assertEqual((empty, cursor), ([], 150))


class OrderPaginationTests(unittest.TestCase):
    def test_pending_group_paginates_both_statuses_in_stable_order(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.execute('CREATE TABLE orders (id TEXT, store_id TEXT, status TEXT, created_at TEXT)')
        # 订单时间取现在附近：007 起列表默认只返回近两天窗口内的订单
        recent = iso(local_now() - timedelta(minutes=30))
        conn.executemany('INSERT INTO orders VALUES (?, ?, ?, ?)', [
            (f'o{i:02}', 'store', 'pending_pay' if i % 2 else 'pending_accept', recent)
            for i in range(25)
        ] + [('other', 'store', 'cooking', recent), ('foreign', 'other', 'pending_accept', recent)])
        def one(sql, params):
            return conn.execute(sql, params).fetchone()
        def all_rows(sql, params):
            return conn.execute(sql, params).fetchall()
        with patch.object(merchant_orders.domain, 'sweep_pending_pay'), \
             patch.object(merchant_orders.db, 'query_one', side_effect=one), \
             patch.object(merchant_orders.db, 'query_all', side_effect=all_rows), \
             patch.object(merchant_orders, 'order_dto', side_effect=lambda row, **_: dict(row)):
            def page(n):
                return merchant_orders.list_orders(status='pending_all', page=n, pageSize=20,
                    date=None, keyword=None, staff={'store_id': 'store'})['data']
            first, second = page(1), page(2)
        conn.close()
        self.assertEqual((first['total'], len(first['list']), len(second['list'])), (25, 20, 5))
        self.assertEqual([item['id'] for item in first['list'] + second['list']],
                         [f'o{i:02}' for i in reversed(range(25))])


if __name__ == '__main__':
    unittest.main()

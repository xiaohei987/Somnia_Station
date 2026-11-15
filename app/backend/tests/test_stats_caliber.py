"""Statistics must share the confirmed-payment and store-timezone rules."""
import sqlite3
import unittest
from unittest.mock import patch

from somnia import domain
from somnia.errors import ApiError
from somnia.routers import merchant_stats


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('CREATE TABLE orders (store_id TEXT, created_at TEXT, status TEXT, total_cents INTEGER, paid_at TEXT)')
        self.conn.executemany('INSERT INTO orders VALUES (?, ?, ?, ?, ?)', [
            ('s', '2026-11-03T16:01:00Z', 'pending_accept', 1000, None),
            ('s', '2026-11-04T02:00:00Z', 'cooking', 2000, '2026-11-04T02:01:00Z'),
            ('s', '2026-11-04T03:00:00Z', 'completed', 4000, '2026-11-04T03:01:00Z'),
            ('s', '2026-11-04T04:00:00Z', 'cancelled', 8000, '2026-11-04T04:01:00Z'),
            ('s', '2026-11-04T16:00:00Z', 'completed', 16000, '2026-11-04T16:01:00Z'),
            ('other', '2026-11-04T05:00:00Z', 'completed', 32000, '2026-11-04T05:01:00Z'),
        ])
        self.query = patch.object(domain.db, 'query_all', side_effect=lambda sql, params: self.conn.execute(sql, params).fetchall())
        self.query.start()

    def tearDown(self):
        self.query.stop(); self.conn.close()

    def test_paid_cancelled_and_local_midnight(self):
        summary = domain.stats_summary('s', '2026-11-04')
        self.assertEqual((summary['revenue'], summary['paidOrderCount'], summary['orderCount'],
                          summary['avgTicket'], summary['completedCount'], summary['cancelledCount']),
                         (6000, 2, 4, 3000, 1, 1))
        trend = domain.stats_revenue('s', '2026-11-04', '2026-11-05')
        self.assertEqual([(v['date'], v['revenue'], v['orderCount']) for v in trend['series']],
                         [('2026-11-04', 6000, 4), ('2026-11-05', 16000, 1)])
        self.assertEqual(trend['totalRevenue'], 22000)

    def test_invalid_or_reversed_dates_are_rejected(self):
        for start, end in [('2026-11-05', '2026-11-04'), ('2026-02-30', '2026-03-01'), ('20261104', '2026-11-05')]:
            with self.subTest(start=start, end=end), self.assertRaises(ApiError):
                merchant_stats.revenue(from_=start, to=end, staff={'store_id': 's'})
        with self.assertRaises(ApiError):
            merchant_stats.summary(date='2026-99-01', staff={'store_id': 's'})

    def test_top_dishes_aggregates_renames_and_excludes_cancelled_and_other_stores(self):
        from datetime import datetime
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.executescript('''
            CREATE TABLE orders (id TEXT, store_id TEXT, created_at TEXT, status TEXT);
            CREATE TABLE order_items (id INTEGER PRIMARY KEY, order_id TEXT, dish_id TEXT, name TEXT, quantity INTEGER, subtotal_cents INTEGER);
            INSERT INTO orders VALUES
              ('o1', 's', '2026-11-03T16:01:00Z', 'completed'),
              ('o2', 's', '2026-11-04T02:00:00Z', 'pending_accept'),
              ('o3', 's', '2026-11-04T03:00:00Z', 'cancelled'),
              ('o4', 's', '2026-11-02T03:00:00Z', 'completed'),
              ('o5', 'other', '2026-11-04T03:00:00Z', 'completed');
            INSERT INTO order_items VALUES
              (1, 'o1', 'dish-a', '旧菜名', 2, 2000),
              (2, 'o2', 'dish-a', '新菜名', 3, 3600),
              (3, 'o3', 'dish-a', '取消菜名', 50, 50000),
              (4, 'o4', 'dish-a', '旧菜名', 4, 4000),
              (5, 'o5', 'dish-a', '其他门店', 100, 100000);
        ''')
        try:
            with patch.object(domain.db, 'query_all', side_effect=lambda sql, params: conn.execute(sql, params).fetchall()), \
                 patch.object(domain, 'today_local_str', return_value='2026-11-04'), \
                 patch.object(domain, 'local_now', return_value=datetime(2026, 11, 4, 12)):
                today = domain.stats_top_dishes('s', 'today')['list']
                week = domain.stats_top_dishes('s', '7d')['list']
            self.assertEqual(today, [{'dishId': 'dish-a', 'name': '新菜名', 'quantity': 5, 'amount': 5600}])
            self.assertEqual(week, [{'dishId': 'dish-a', 'name': '新菜名', 'quantity': 9, 'amount': 9600}])
            conn.executemany('INSERT INTO order_items VALUES (?, ?, ?, ?, ?, ?)', [
                (10 + i, 'o2', 'rank-%02d' % i, '排行菜%d' % i, i + 1, (i + 1) * 100)
                for i in range(11)
            ])
            with patch.object(domain.db, 'query_all', side_effect=lambda sql, params: conn.execute(sql, params).fetchall()), \
                 patch.object(domain, 'today_local_str', return_value='2026-11-04'):
                top = domain.stats_top_dishes('s', 'today', 10)['list']
            self.assertEqual(len(top), 10)
            self.assertEqual([item['quantity'] for item in top], sorted([item['quantity'] for item in top], reverse=True))
            self.assertNotIn('rank-00', [item['dishId'] for item in top])
        finally:
            conn.close()


if __name__ == '__main__': unittest.main()

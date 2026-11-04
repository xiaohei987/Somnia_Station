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


if __name__ == '__main__': unittest.main()

"""旧版数据库升级时保留菜品、订单和订单明细。"""
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from somnia import config, db


class CustomerMigrationTests(unittest.TestCase):
    def test_parallel_write_does_not_commit_another_transaction(self):
        original = db._conn
        db._conn = sqlite3.connect(':memory:', check_same_thread=False)
        db._conn.execute('CREATE TABLE test_values (value TEXT)')
        attempted = threading.Event()
        worker = None
        try:
            def insert_other():
                attempted.set()
                db.execute("INSERT INTO test_values VALUES ('other')")
            with self.assertRaises(RuntimeError):
                with db.write() as conn:
                    conn.execute("INSERT INTO test_values VALUES ('rolled-back')")
                    worker = threading.Thread(target=insert_other)
                    worker.start()
                    self.assertTrue(attempted.wait(2))
                    raise RuntimeError('rollback')
            worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertEqual([row[0] for row in db.query_all('SELECT value FROM test_values')], ['other'])
        finally:
            if worker:
                worker.join(2)
            db._conn.close()
            db._conn = original

    def test_upgrade_legacy_database(self):
        old_schema = (db.SCHEMA
            .replace("  specs_json    TEXT NOT NULL DEFAULT '[]',\n", '')
            .replace("  skus_json     TEXT NOT NULL DEFAULT '[]',\n", '')
            .replace("  dining_type      TEXT NOT NULL DEFAULT 'dine_in',\n", '')
            .replace("  pickup_no        TEXT,\n", '')
            .replace("  note          TEXT NOT NULL DEFAULT '',\n  sku_id        TEXT,\n  specs_json    TEXT NOT NULL DEFAULT '[]'\n", "  note          TEXT NOT NULL DEFAULT ''\n"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'legacy.sqlite'
            conn = sqlite3.connect(path)
            conn.executescript(old_schema)
            conn.execute("INSERT INTO dishes (id,store_id,category_id,name,price_cents,created_at,updated_at) VALUES ('d','s','c','旧菜',500,'t','t')")
            conn.execute("INSERT INTO orders (id,no,store_id,table_id,table_session_id,status,created_at,updated_at) VALUES ('o','old','s','t','session','cooking','t','t')")
            conn.execute("INSERT INTO order_items (order_id,dish_id,name,price_cents,quantity,subtotal_cents) VALUES ('o','d','旧菜',500,1,500)")
            conn.commit()
            conn.close()
            original = db._conn
            db._conn = None
            try:
                with patch.object(config, 'DB_PATH', path), patch.object(config, 'ensure_dirs'):
                    upgraded = db.connect()
                    dish = upgraded.execute("SELECT * FROM dishes WHERE id='d'").fetchone()
                    order = upgraded.execute("SELECT * FROM orders WHERE id='o'").fetchone()
                    item = upgraded.execute("SELECT * FROM order_items WHERE order_id='o'").fetchone()
                    self.assertEqual((dish['name'], dish['specs_json']), ('旧菜', '[]'))
                    self.assertEqual((order['status'], order['dining_type'], order['pickup_no']), ('cooking', 'dine_in', None))
                    self.assertEqual((item['price_cents'], item['sku_id'], item['specs_json']), (500, None, '[]'))
                    upgraded.close()
                    db._conn = None
                    reopened = db.connect()
                    self.assertEqual(reopened.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 1)
                    reopened.close()
            finally:
                db._conn = original


if __name__ == '__main__':
    unittest.main()

"""Old orders retain their payment history and original offline semantics."""
import sqlite3
from pathlib import Path
from unittest.mock import patch

from somnia import config, db, domain


def test_upgrade_does_not_reclassify_or_clear_historical_orders(tmp_path):
    previous = db._conn
    db._conn = None
    path = Path(tmp_path) / 'old.db'
    old_schema = db.SCHEMA.replace("  payment_origin   TEXT NOT NULL DEFAULT 'legacy',\n", '')
    raw = sqlite3.connect(path)
    raw.executescript(old_schema)
    raw.execute("INSERT INTO stores (id,name,payment_mode,created_at,updated_at) VALUES ('s','Shop','offline','old','old')")
    raw.execute("INSERT INTO dining_tables (id,store_id,name,table_code,created_at,updated_at) VALUES ('t','s','1','code','old','old')")
    raw.execute("INSERT INTO orders (id,no,store_id,table_id,table_session_id,status,total_cents,created_at,updated_at,paid_at) VALUES ('paid','n1','s','t','ts','cooking',100,'old','old','2026-01-01T00:00:00Z')")
    raw.execute("INSERT INTO orders (id,no,store_id,table_id,table_session_id,status,total_cents,created_at,updated_at) VALUES ('unpaid','n2','s','t','ts','pending_accept',200,'old','old')")
    raw.commit()
    raw.close()
    try:
        with patch.multiple(config, DATA_DIR=tmp_path, DB_PATH=path):
            rows = db.connect().execute('SELECT id,payment_origin,paid_at FROM orders ORDER BY id').fetchall()
            assert [(row['id'], row['payment_origin'], row['paid_at']) for row in rows] == [
                ('paid', 'legacy', '2026-01-01T00:00:00Z'), ('unpaid', 'legacy', None)]
            db.execute("UPDATE stores SET payment_mode='vmq' WHERE id='s'")
            assert domain.transition_order('unpaid', 'accept', 'staff')['paidAt']
            assert db.query_one("SELECT paid_at FROM orders WHERE id='paid'")['paid_at'] == '2026-01-01T00:00:00Z'
            db._conn.close()
            db._conn = None
            assert db.connect().execute("SELECT payment_origin FROM orders WHERE id='paid'").fetchone()['payment_origin'] == 'legacy'
            # 模拟旧版本错误释放的 Vmq 已出餐未付单，以及仅剩已取消订单的桌台。
            db.execute("UPDATE orders SET payment_origin='vmq',status='completed',paid_at=NULL,customer_cleared_at='old' WHERE id='unpaid'")
            db.execute("UPDATE orders SET customer_cleared_at='old' WHERE id='paid'")
            db.execute("UPDATE dining_tables SET status='free' WHERE id='t'")
            db._conn.close()
            db._conn = None
            assert db.query_one("SELECT status FROM dining_tables WHERE id='t'")['status'] == 'dining'
            db.execute("UPDATE orders SET status='cancelled' WHERE id='unpaid'")
            db._conn.close()
            db._conn = None
            assert db.query_one("SELECT status FROM dining_tables WHERE id='t'")['status'] == 'free'
            db._conn.close()
            db._conn = None
    finally:
        if db._conn is not None:
            db._conn.close()
        db._conn = previous

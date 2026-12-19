"""SQLite 访问层：单文件库 + WAL，写操作走串行锁，满足单店并发（30 桌同时点餐）。"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterable, List, Optional

from . import config

_conn: Optional[sqlite3.Connection] = None
_write_lock = threading.RLock()

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS stores (
  id            TEXT PRIMARY KEY,
  name          TEXT NOT NULL,
  announcement  TEXT NOT NULL DEFAULT '',
  open_time     TEXT NOT NULL DEFAULT '09:00',
  close_time    TEXT NOT NULL DEFAULT '22:00',
  is_open       INTEGER NOT NULL DEFAULT 1 CHECK (is_open IN (0, 1)),
  theme_color   TEXT NOT NULL DEFAULT '#ff6b35',
  default_diners INTEGER NOT NULL DEFAULT 1,
  payment_mode  TEXT NOT NULL DEFAULT 'offline',   -- offline=到店付(下单即待接单) / online=在线支付(下单进待支付)
  phone         TEXT NOT NULL DEFAULT '',
  address       TEXT NOT NULL DEFAULT '',
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS staff (
  id            TEXT PRIMARY KEY,
  store_id      TEXT NOT NULL,
  username      TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  display_name  TEXT NOT NULL,
  role          TEXT NOT NULL DEFAULT 'manager',    -- 历史遗留：统一商家账号恒为 manager（ADR-0003），新代码不得依赖
  active        INTEGER NOT NULL DEFAULT 1,
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS merchant_sessions (
  id TEXT PRIMARY KEY, staff_id TEXT NOT NULL, refresh_hash TEXT NOT NULL UNIQUE,
  idle_expires INTEGER NOT NULL, absolute_expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, previous_hash TEXT, request_id TEXT
);

CREATE TABLE IF NOT EXISTS dining_tables (
  id         TEXT PRIMARY KEY,
  store_id   TEXT NOT NULL,
  name       TEXT NOT NULL,
  table_code TEXT NOT NULL UNIQUE,
  seats      INTEGER NOT NULL DEFAULT 4,
  current_diners INTEGER,
  status     TEXT NOT NULL DEFAULT 'free',          -- free / dining
  enabled    INTEGER NOT NULL DEFAULT 1,
  sort       INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
  id         TEXT PRIMARY KEY,
  store_id   TEXT NOT NULL,
  name       TEXT NOT NULL,
  sort       INTEGER NOT NULL DEFAULT 0,
  enabled    INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dishes (
  id            TEXT PRIMARY KEY,
  store_id      TEXT NOT NULL,
  category_id   TEXT NOT NULL,
  name          TEXT NOT NULL,
  price_cents   INTEGER NOT NULL,
  image         TEXT NOT NULL DEFAULT '',
  description   TEXT NOT NULL DEFAULT '',
  specs_json    TEXT NOT NULL DEFAULT '[]',
  skus_json     TEXT NOT NULL DEFAULT '[]',
  status        TEXT NOT NULL DEFAULT 'on',          -- on / off / soldout
  monthly_sales INTEGER NOT NULL DEFAULT 0,
  sort          INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dishes_category ON dishes(category_id);

CREATE TABLE IF NOT EXISTS table_sessions (
  id           TEXT PRIMARY KEY,
  token        TEXT NOT NULL UNIQUE,
  store_id     TEXT NOT NULL,
  table_id     TEXT NOT NULL,
  device_json  TEXT NOT NULL DEFAULT '{}',
  created_at   TEXT NOT NULL,
  expires_at   TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  revoked      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sessions_table ON table_sessions(table_id);

CREATE TABLE IF NOT EXISTS orders (
  id               TEXT PRIMARY KEY,
  no               TEXT NOT NULL UNIQUE,
  store_id         TEXT NOT NULL,
  table_id         TEXT NOT NULL,
  table_name       TEXT,                                 -- 下单时桌名快照（桌台删除后历史展示用）
  table_session_id TEXT NOT NULL,
  dining_type      TEXT NOT NULL DEFAULT 'dine_in',
  payment_origin   TEXT NOT NULL DEFAULT 'legacy',
  pickup_no        TEXT,
  status           TEXT NOT NULL,
  diners           INTEGER NOT NULL DEFAULT 1,
  note             TEXT NOT NULL DEFAULT '',
  total_cents      INTEGER NOT NULL DEFAULT 0,
  item_count       INTEGER NOT NULL DEFAULT 0,
  reject_reason    TEXT NOT NULL DEFAULT '',
  client_order_no  TEXT NOT NULL DEFAULT '',
  created_at       TEXT NOT NULL,
  paid_at          TEXT,
  accepted_at      TEXT,
  completed_at     TEXT,
  cancelled_at     TEXT,
  accepted_by      TEXT,
  -- 顾客端清空标记（2026-11-12）：桌台释放或结算确认到账后置时间戳，
  -- 顾客 GET /orders 过滤该标记，订单页清空不留记录；商家端数据与统计不受影响。
  customer_cleared_at TEXT,
  updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_store_status ON orders(store_id, status, created_at);
CREATE INDEX IF NOT EXISTS idx_orders_table ON orders(table_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_idem ON orders(table_session_id, client_order_no)
  WHERE client_order_no <> '';

CREATE TABLE IF NOT EXISTS order_items (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id      TEXT NOT NULL,
  dish_id       TEXT NOT NULL,
  name          TEXT NOT NULL,
  price_cents   INTEGER NOT NULL,
  quantity      INTEGER NOT NULL,
  subtotal_cents INTEGER NOT NULL,
  note          TEXT NOT NULL DEFAULT '',
  sku_id        TEXT,
  specs_json    TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);

CREATE TABLE IF NOT EXISTS order_status_logs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id    TEXT NOT NULL,
  from_status TEXT NOT NULL,
  to_status   TEXT NOT NULL,
  operator    TEXT NOT NULL,
  reason      TEXT NOT NULL DEFAULT '',
  at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_order ON order_status_logs(order_id);

CREATE TABLE IF NOT EXISTS service_calls (
  id          TEXT PRIMARY KEY,
  store_id    TEXT NOT NULL,
  table_id    TEXT NOT NULL,
  table_name  TEXT,                                   -- 呼叫时桌名快照（桌台删除后历史展示用）
  session_id  TEXT NOT NULL,
  kind        TEXT NOT NULL DEFAULT 'service',      -- service / bill / water
  checkout_required INTEGER NOT NULL DEFAULT 0,
  status      TEXT NOT NULL DEFAULT 'pending',      -- pending / resolved
  note        TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL,
  resolved_at TEXT
);

-- The external payment may remain payable even after a local timeout. Keep
-- reservations until reconciliation proves it is safe to release them.
CREATE TABLE IF NOT EXISTS vmq_settings (
  store_id TEXT PRIMARY KEY,
  base_url TEXT NOT NULL,
  callback_base_url TEXT NOT NULL,
  account_id TEXT NOT NULL,
  secret TEXT NOT NULL,
  wechat_enabled INTEGER NOT NULL DEFAULT 0,
  alipay_enabled INTEGER NOT NULL DEFAULT 0,
  wechat_verified INTEGER NOT NULL DEFAULT 0,
  alipay_verified INTEGER NOT NULL DEFAULT 0,
  wechat_digest TEXT NOT NULL DEFAULT '',
  alipay_digest TEXT NOT NULL DEFAULT '',
  -- 留存商家上传的静态收款码图片（≤2 MB），供结算抽屉展示（变更 014 起所有结算入口统一）；密钥与部署配置不回传客户端。
  wechat_image BLOB,
  alipay_image BLOB,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS retired_payment_accounts (
  account_id TEXT NOT NULL,
  channel INTEGER NOT NULL CHECK (channel IN (1, 2)),
  retired_at TEXT NOT NULL,
  retired_by TEXT NOT NULL,
  reason TEXT NOT NULL,
  PRIMARY KEY (account_id, channel)
);
-- A crash leaves this guard in place; an operator must reconcile Vmq before clearing it.
CREATE TABLE IF NOT EXISTS vmq_configuration_guard (
  store_id TEXT PRIMARY KEY,
  started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS table_checkouts (
  id TEXT PRIMARY KEY,
  store_id TEXT NOT NULL,
  table_id TEXT NOT NULL,
  session_id TEXT NOT NULL,
  call_id TEXT NOT NULL,
  account_id TEXT NOT NULL,
  channel INTEGER NOT NULL CHECK (channel IN (1, 2)),
  total_cents INTEGER NOT NULL CHECK (total_cents > 0),
  state TEXT NOT NULL CHECK (state IN ('creating', 'waiting', 'review', 'paid', 'closed')),
  amount_reserved INTEGER NOT NULL DEFAULT 1 CHECK (amount_reserved IN (0, 1)),
  external_order_id TEXT,
  external_expires_at TEXT,
  external_closed_at TEXT,
  isolation_confirmed_at TEXT,
  pay_url TEXT,
  manual_amount INTEGER,
  created_at TEXT NOT NULL,
  paid_at TEXT,
  confirmation_source TEXT,
  confirmed_by TEXT,
  confirmation_reason TEXT NOT NULL DEFAULT ''
);
-- One live checkout per table (backend-0003): settlement aggregates orders
-- across the table's sessions, so a session-scoped lock could let two sessions
-- of the same table reserve the same orders. A review checkout still blocks a
-- replacement unless its external payment order was verified closed (cannot be
-- paid), which is what lets the settlement drawer switch channels (F-M014).
CREATE UNIQUE INDEX IF NOT EXISTS uq_checkout_live_table ON table_checkouts(store_id, table_id)
  WHERE state IN ('creating', 'waiting') OR (state='review' AND external_closed_at IS NULL);
CREATE UNIQUE INDEX IF NOT EXISTS uq_checkout_reserved_amount ON table_checkouts(account_id, channel, total_cents)
  WHERE amount_reserved=1;
CREATE TABLE IF NOT EXISTS checkout_orders (
  checkout_id TEXT NOT NULL,
  order_id TEXT NOT NULL,
  order_no TEXT NOT NULL,
  total_cents INTEGER NOT NULL,
  items_json TEXT NOT NULL,
  locked INTEGER NOT NULL DEFAULT 1 CHECK (locked IN (0, 1)),
  PRIMARY KEY (checkout_id, order_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_checkout_locked_order ON checkout_orders(order_id) WHERE locked=1;
CREATE TABLE IF NOT EXISTS checkout_audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  checkout_id TEXT NOT NULL,
  event TEXT NOT NULL,
  actor TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checkout_incidents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  store_id TEXT NOT NULL,
  checkout_id TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL,
  details_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  resolved_at TEXT,
  resolved_by TEXT,
  resolution TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS events (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  store_id     TEXT NOT NULL,
  type         TEXT NOT NULL,                       -- order.created / order.status / service_call.created ...
  order_id     TEXT NOT NULL DEFAULT '',
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_store ON events(store_id, id);

-- Persist test-tool request results so an interrupted response can be checked
-- or safely retried without applying the same operation twice.
CREATE TABLE IF NOT EXISTS tester_operations (
  request_id TEXT PRIMARY KEY,
  action TEXT NOT NULL,
  result_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_logs (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  store_id   TEXT NOT NULL DEFAULT '',
  table_id   TEXT NOT NULL DEFAULT '',
  event      TEXT NOT NULL,                         -- scan / add_to_cart / submit_order / view_menu
  payload    TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
"""


def _close_pre_table_checkout_duplicates(conn: sqlite3.Connection) -> None:
    """backend-0003 迁移前置：SCHEMA 的表级唯一索引（每桌一张活跃结算单）创建前，
    把旧「按会话互斥」可能遗留的同桌多张活跃结算单收敛为最新一张。其余行无法本地
    核实其外部支付单状态，置为 closed、释放快照锁并写入迁移事件等待人工核对；
    外部迟到回调仍会进入待核对，不会静默入账。"""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='table_checkouts'").fetchone():
        return
    groups = conn.execute(
        "SELECT 1 FROM table_checkouts"
        " WHERE state IN ('creating','waiting') OR (state='review' AND external_closed_at IS NULL)"
        " GROUP BY store_id, table_id HAVING COUNT(*) > 1 LIMIT 1").fetchone()
    if not groups:
        return
    from .utils import now_iso
    now = now_iso()
    losers = conn.execute(
        "SELECT tc.id, tc.store_id FROM table_checkouts tc"
        " WHERE (tc.state IN ('creating','waiting') OR (tc.state='review' AND tc.external_closed_at IS NULL))"
        " AND EXISTS (SELECT 1 FROM table_checkouts newer WHERE newer.store_id=tc.store_id AND newer.table_id=tc.table_id"
        "  AND (newer.state IN ('creating','waiting') OR (newer.state='review' AND newer.external_closed_at IS NULL))"
        "  AND (newer.created_at > tc.created_at OR (newer.created_at = tc.created_at AND newer.id > tc.id)))").fetchall()
    for row in losers:
        conn.execute("UPDATE table_checkouts SET state='closed',amount_reserved=0,external_closed_at=COALESCE(external_closed_at,?) WHERE id=?", (now, row['id']))
        conn.execute('UPDATE checkout_orders SET locked=0 WHERE checkout_id=?', (row['id'],))
        conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,created_at) VALUES (?,?,?,?)',
                     (row['store_id'], row['id'], 'table_scope_migration_closed', now))


def sync_table_occupancy(conn, store_id, table_id):
    """在订单写事务内同步桌态。历史误释放的未付结算单也必须能重新进入结算。"""
    active = conn.execute(
        "SELECT diners FROM orders WHERE store_id=? AND table_id=? AND dining_type='dine_in'"
        " AND status!='cancelled' AND ((payment_origin='vmq' AND paid_at IS NULL)"
        " OR (customer_cleared_at IS NULL AND (paid_at IS NULL OR status!='completed')))"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1", (store_id, table_id)
    ).fetchone()
    status, diners = ('dining', active['diners']) if active else ('free', None)
    conn.execute("UPDATE dining_tables SET status=?,current_diners=? WHERE store_id=? AND id=?"
                 " AND enabled=1 AND (status!=? OR current_diners IS NOT ?)",
                 (status, diners, store_id, table_id, status, diners))


def connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        config.ensure_dirs()
        _conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False, timeout=15)
        _conn.row_factory = sqlite3.Row
        _close_pre_table_checkout_duplicates(_conn)
        _conn.executescript(SCHEMA)
        from . import payment_listener_inbox
        from .routers import payment_listener
        _conn.executescript(payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
        listener_columns = {row[1] for row in _conn.execute("PRAGMA table_info(payment_listener_devices)")}
        if "vmq_heartbeat" not in listener_columns:
            _conn.execute("ALTER TABLE payment_listener_devices ADD COLUMN vmq_heartbeat TEXT")
        if "local_review" not in listener_columns:
            _conn.execute("ALTER TABLE payment_listener_devices ADD COLUMN local_review INTEGER NOT NULL DEFAULT 0")
        store_columns = {row[1] for row in _conn.execute("PRAGMA table_info(stores)")}
        if "is_open" not in store_columns:
            from .utils import is_store_open, local_now
            # One transaction ensures an interrupted migration cannot leave defaults behind.
            _conn.execute("BEGIN IMMEDIATE")
            try:
                _conn.execute("ALTER TABLE stores ADD COLUMN is_open INTEGER NOT NULL DEFAULT 1 CHECK (is_open IN (0, 1))")
                moment = local_now()
                for row in _conn.execute("SELECT id, open_time, close_time FROM stores").fetchall():
                    _conn.execute("UPDATE stores SET is_open=? WHERE id=?", (int(is_store_open(row["open_time"], row["close_time"], moment)), row["id"]))
                _conn.commit()
            except Exception:
                _conn.rollback()
                raise
        columns = {row[1] for row in _conn.execute("PRAGMA table_info(merchant_sessions)")}
        if "previous_hash" not in columns: _conn.execute("ALTER TABLE merchant_sessions ADD COLUMN previous_hash TEXT")
        if "request_id" not in columns: _conn.execute("ALTER TABLE merchant_sessions ADD COLUMN request_id TEXT")
        order_columns = {row[1] for row in _conn.execute("PRAGMA table_info(orders)")}
        if "dining_type" not in order_columns:
            _conn.execute("ALTER TABLE orders ADD COLUMN dining_type TEXT NOT NULL DEFAULT 'dine_in'")
        if "pickup_no" not in order_columns:
            _conn.execute("ALTER TABLE orders ADD COLUMN pickup_no TEXT")
        if "payment_origin" not in order_columns:
            _conn.execute("ALTER TABLE orders ADD COLUMN payment_origin TEXT NOT NULL DEFAULT 'legacy'")
        if "table_name" not in order_columns:
            _conn.execute("ALTER TABLE orders ADD COLUMN table_name TEXT")
        if "customer_cleared_at" not in order_columns:
            _conn.execute("ALTER TABLE orders ADD COLUMN customer_cleared_at TEXT")
        call_columns = {row[1] for row in _conn.execute("PRAGMA table_info(service_calls)")}
        if "checkout_required" not in call_columns:
            _conn.execute("ALTER TABLE service_calls ADD COLUMN checkout_required INTEGER NOT NULL DEFAULT 0")
            _conn.execute("UPDATE service_calls SET checkout_required=1 WHERE kind='bill' AND EXISTS (SELECT 1 FROM orders WHERE orders.table_session_id=service_calls.session_id AND orders.payment_origin='vmq')")
        if "table_name" not in call_columns:
            _conn.execute("ALTER TABLE service_calls ADD COLUMN table_name TEXT")
        checkout_columns = {row[1] for row in _conn.execute("PRAGMA table_info(table_checkouts)")}
        if "external_expires_at" not in checkout_columns:
            _conn.execute("ALTER TABLE table_checkouts ADD COLUMN external_expires_at TEXT")
        if "external_closed_at" not in checkout_columns:
            _conn.execute("ALTER TABLE table_checkouts ADD COLUMN external_closed_at TEXT")
        if "isolation_confirmed_at" not in checkout_columns:
            _conn.execute("ALTER TABLE table_checkouts ADD COLUMN isolation_confirmed_at TEXT")
        vmq_columns = {row[1] for row in _conn.execute("PRAGMA table_info(vmq_settings)")}
        for column in ('wechat_digest', 'alipay_digest'):
            if column not in vmq_columns:
                _conn.execute("ALTER TABLE vmq_settings ADD COLUMN %s TEXT NOT NULL DEFAULT ''" % column)
        # F-M014：留存上传的静态收款码图片（≤2 MB），供结算抽屉展示（变更 014 起所有结算入口统一）。
        if 'wechat_image' not in vmq_columns:
            _conn.execute('ALTER TABLE vmq_settings ADD COLUMN wechat_image BLOB')
        if 'alipay_image' not in vmq_columns:
            _conn.execute('ALTER TABLE vmq_settings ADD COLUMN alipay_image BLOB')
        # Existing databases keep the live-session index until it is dropped
        # here; the table-scoped form (backend-0003) was already ensured by SCHEMA.
        index_row = _conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name='uq_checkout_live_session'").fetchone()
        if index_row:
            _conn.execute('DROP INDEX uq_checkout_live_session')
        incident_columns = {row[1] for row in _conn.execute("PRAGMA table_info(checkout_incidents)")}
        if "details_json" not in incident_columns:
            _conn.execute("ALTER TABLE checkout_incidents ADD COLUMN details_json TEXT NOT NULL DEFAULT '{}'")
        table_columns = {row[1] for row in _conn.execute("PRAGMA table_info(dining_tables)")}
        if "current_diners" not in table_columns:
            _conn.execute("ALTER TABLE dining_tables ADD COLUMN current_diners INTEGER")
        dish_columns = {row[1] for row in _conn.execute("PRAGMA table_info(dishes)")}
        if "specs_json" not in dish_columns:
            _conn.execute("ALTER TABLE dishes ADD COLUMN specs_json TEXT NOT NULL DEFAULT '[]'")
        if "skus_json" not in dish_columns:
            _conn.execute("ALTER TABLE dishes ADD COLUMN skus_json TEXT NOT NULL DEFAULT '[]'")
        item_columns = {row[1] for row in _conn.execute("PRAGMA table_info(order_items)")}
        if "sku_id" not in item_columns:
            _conn.execute("ALTER TABLE order_items ADD COLUMN sku_id TEXT")
        if "specs_json" not in item_columns:
            _conn.execute("ALTER TABLE order_items ADD COLUMN specs_json TEXT NOT NULL DEFAULT '[]'")
        for table in _conn.execute("SELECT store_id,id FROM dining_tables").fetchall():
            sync_table_occupancy(_conn, table['store_id'], table['id'])
        _conn.commit()
    return _conn


@contextmanager
def read():
    with _write_lock:
        yield connect()


@contextmanager
def write():
    """写事务：全局串行，避免 SQLite busy，并保证「订单号自增」「状态迁移」原子。"""
    with _write_lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def query_all(sql: str, params: Iterable[Any] = ()) -> List[sqlite3.Row]:
    with _write_lock:
        cur = connect().execute(sql, tuple(params))
        return cur.fetchall()


def query_one(sql: str, params: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
    with _write_lock:
        return connect().execute(sql, tuple(params)).fetchone()


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    with write() as conn:
        conn.execute(sql, tuple(params))

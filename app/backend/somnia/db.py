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
  role          TEXT NOT NULL DEFAULT 'staff',      -- staff=店员 / manager=店长
  active        INTEGER NOT NULL DEFAULT 1,
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dining_tables (
  id         TEXT PRIMARY KEY,
  store_id   TEXT NOT NULL,
  name       TEXT NOT NULL,
  table_code TEXT NOT NULL UNIQUE,
  seats      INTEGER NOT NULL DEFAULT 4,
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
  table_session_id TEXT NOT NULL,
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
  note          TEXT NOT NULL DEFAULT ''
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
  session_id  TEXT NOT NULL,
  kind        TEXT NOT NULL DEFAULT 'service',      -- service / bill / water
  status      TEXT NOT NULL DEFAULT 'pending',      -- pending / resolved
  note        TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL,
  resolved_at TEXT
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

CREATE TABLE IF NOT EXISTS usage_logs (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  store_id   TEXT NOT NULL DEFAULT '',
  table_id   TEXT NOT NULL DEFAULT '',
  event      TEXT NOT NULL,                         -- scan / add_to_cart / submit_order / view_menu
  payload    TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        config.ensure_dirs()
        _conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False, timeout=15)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        _conn.commit()
    return _conn


@contextmanager
def read():
    yield connect()


@contextmanager
def write():
    """写事务：全局串行，避免 SQLite busy，并保证「订单号自增」「状态迁移」原子。"""
    conn = connect()
    with _write_lock:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def query_all(sql: str, params: Iterable[Any] = ()) -> List[sqlite3.Row]:
    cur = connect().execute(sql, tuple(params))
    return cur.fetchall()


def query_one(sql: str, params: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
    return connect().execute(sql, tuple(params)).fetchone()


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    conn = connect()
    conn.execute(sql, tuple(params))
    conn.commit()

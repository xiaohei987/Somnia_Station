import sqlite3
from concurrent.futures import ThreadPoolExecutor
import pytest
from somnia import payment_listener_inbox as inbox

EVENT = 'a' * 32
NOW = '2026-11-05T00:00:00Z'

def setup_db(path):
    with sqlite3.connect(path) as conn:
        conn.executescript(inbox.SCHEMA)

def test_duplicate_identity_and_same_amount_are_distinct(tmp_path):
    path = tmp_path / 'events.sqlite'
    setup_db(path)
    with sqlite3.connect(path) as conn:
        assert inbox.receive(conn, 'store', 'device', EVENT, 1, 100, NOW)
        assert not inbox.receive(conn, 'store', 'device', EVENT, 1, 100, NOW)
        with pytest.raises(inbox.EventConflict):
            inbox.receive(conn, 'store', 'device', EVENT, 2, 100, NOW)
        assert inbox.receive(conn, 'store', 'device', 'b' * 32, 1, 100, NOW)

def test_concurrent_duplicate_and_claim_only_once(tmp_path):
    path = tmp_path / 'events.sqlite'
    setup_db(path)
    def submit(_):
        with sqlite3.connect(path, timeout=15) as conn:
            return inbox.receive(conn, 'store', 'device', EVENT, 1, 100, NOW)
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(submit, range(20))) == 1
    def claim(_):
        with sqlite3.connect(path, timeout=15) as conn:
            return inbox.claim(conn, 'store', 'device', EVENT, NOW)
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(claim, range(20))) == 1

def test_restart_and_unknown_response_never_retry(tmp_path):
    path = tmp_path / 'events.sqlite'
    setup_db(path)
    with sqlite3.connect(path) as conn:
        inbox.receive(conn, 'store', 'device', EVENT, 1, 100, NOW)
        assert inbox.claim(conn, 'store', 'device', EVENT, NOW)
    with sqlite3.connect(path) as conn:
        assert inbox.recover_interrupted(conn, NOW) == 1
        assert not inbox.claim(conn, 'store', 'device', EVENT, NOW)
        assert not inbox.finish(conn, 'store', 'device', EVENT, NOW, True)
        assert conn.execute('SELECT state FROM payment_listener_events').fetchone()[0] == 'review'
        inbox.receive(conn, 'store', 'device', 'b' * 32, 1, 100, NOW)
        assert inbox.claim(conn, 'store', 'device', 'b' * 32, NOW)
        assert inbox.finish(conn, 'store', 'device', 'b' * 32, NOW, False)
        assert not inbox.claim(conn, 'store', 'device', 'b' * 32, NOW)

@pytest.mark.parametrize('channel,amount', [(True, 100), (1, True), (3, 100), (1, 0), (1, 2**63)])
def test_invalid_events_are_rejected(tmp_path, channel, amount):
    path = tmp_path / 'events.sqlite'
    setup_db(path)
    with sqlite3.connect(path) as conn, pytest.raises(ValueError):
        inbox.receive(conn, 'store', 'device', EVENT, channel, amount, NOW)

def test_dispatch_timestamps_are_unique_and_survive_reopen(tmp_path, monkeypatch):
    path = tmp_path / 'events.sqlite'
    setup_db(path)
    monkeypatch.setattr(inbox.time, 'time', lambda: 1700000000.0)
    with sqlite3.connect(path) as conn:
        assert inbox.next_dispatch_millis(conn) == 1700000000000
        assert inbox.next_dispatch_millis(conn) == 1700000000001
    with sqlite3.connect(path) as conn:
        assert inbox.next_dispatch_millis(conn) == 1700000000002
        conn.execute('UPDATE payment_listener_clock SET last_ms=?', (1700000002000,))
        assert inbox.next_dispatch_millis(conn) is None


def test_existing_listener_device_migrates_without_losing_authorization(tmp_path, monkeypatch):
    from somnia import config, db
    path = tmp_path / 'old.sqlite'
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE payment_listener_devices (store_id TEXT PRIMARY KEY,device_id TEXT NOT NULL,token_hash TEXT NOT NULL UNIQUE,paired_at TEXT NOT NULL,paired_by TEXT NOT NULL,last_heartbeat TEXT,connected INTEGER NOT NULL DEFAULT 0)')
        conn.execute("INSERT INTO payment_listener_devices VALUES ('store','device','hash','old','manager','old',1)")
    previous = db._conn
    monkeypatch.setattr(config, 'DB_PATH', path)
    db._conn = None
    try:
        row = db.connect().execute('SELECT * FROM payment_listener_devices WHERE store_id=?', ('store',)).fetchone()
        assert row['device_id'] == 'device' and row['token_hash'] == 'hash'
        assert row['vmq_heartbeat'] is None and row['local_review'] == 0
    finally:
        db._conn.close()
        db._conn = previous

"""Durable listener inbox primitives, not yet connected to an API or dispatcher.

Commit a claim before upstream IO. An interrupted claim requires reconciliation.
"""
import re
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS payment_listener_clock (id INTEGER PRIMARY KEY CHECK(id=1), last_ms INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payment_listener_events (
 store_id TEXT NOT NULL, device_id TEXT NOT NULL, event_id TEXT NOT NULL,
 channel INTEGER NOT NULL CHECK(channel IN (1,2)),
 amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('received','sending','forwarded','review')),
 PRIMARY KEY(store_id,device_id,event_id)
);
"""

class EventConflict(ValueError):
    """The same event identifier was reused with different contents."""


def receive(conn, store_id, device_id, event_id, channel, amount_cents, now):
    """Persist a clue; caller authenticates and commits before acknowledging."""
    if (not store_id or not device_id or not isinstance(event_id, str)
            or not re.fullmatch(r'[0-9a-f]{32}', event_id)
            or type(channel) is not int or channel not in (1, 2)
            or type(amount_cents) is not int or not 0 < amount_cents <= 9223372036854775807
            or not now):
        raise ValueError('invalid listener event')
    inserted = conn.execute(
        "INSERT OR IGNORE INTO payment_listener_events "
        "(store_id,device_id,event_id,channel,amount_cents,created_at,updated_at,state) "
        "VALUES (?,?,?,?,?,?,?,'received')",
        (store_id, device_id, event_id, channel, amount_cents, now, now)).rowcount
    if inserted:
        return True
    existing = conn.execute(
        'SELECT channel,amount_cents FROM payment_listener_events WHERE store_id=? AND device_id=? AND event_id=?',
        (store_id, device_id, event_id)).fetchone()
    if existing is None or tuple(existing) != (channel, amount_cents):
        raise EventConflict('listener event contents differ')
    return False


def claim(conn, store_id, device_id, event_id, now):
    """Claim once; caller must commit before initiating the upstream request."""
    return conn.execute(
        "UPDATE payment_listener_events SET state='sending',updated_at=? "
        "WHERE store_id=? AND device_id=? AND event_id=? AND state='received'",
        (now, store_id, device_id, event_id)).rowcount == 1


def finish(conn, store_id, device_id, event_id, now, confirmed_response):
    """Record upstream result; this is never proof of receipt."""
    if type(confirmed_response) is not bool:
        raise ValueError('invalid response status')
    return conn.execute(
        "UPDATE payment_listener_events SET state=?,updated_at=? "
        "WHERE store_id=? AND device_id=? AND event_id=? AND state='sending'",
        ('forwarded' if confirmed_response else 'review', now, store_id, device_id, event_id)).rowcount == 1


def recover_interrupted(conn, now):
    """Call only at startup, before dispatch; interrupted sends need review."""
    return conn.execute(
        "UPDATE payment_listener_events SET state='review',updated_at=? WHERE state='sending'", (now,)).rowcount


def next_dispatch_millis(conn):
    """Reserve a unique upstream timestamp across events and process restarts."""
    now = int(time.time() * 1000)
    row = conn.execute('SELECT last_ms FROM payment_listener_clock WHERE id=1').fetchone()
    candidate = max(now, row[0] + 1 if row else now)
    # Vmq rejects excessive clock skew. Never advance a persistent clock far
    # into the future or risk matching a different transaction.
    if candidate - now > 1000:
        return None
    conn.execute('INSERT OR REPLACE INTO payment_listener_clock (id,last_ms) VALUES (1,?)', (candidate,))
    return candidate

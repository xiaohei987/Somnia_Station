"""Authenticated device pairing and receipt clues for the embedded listener."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import threading
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, StrictInt

from .. import db, payment_listener_inbox as inbox
from ..deps import require_merchant, _bearer
from ..errors import ApiError, E_AUTH, E_FORBIDDEN, E_PARAM, E_STATUS_CONFLICT, ok
from ..seed import TEST_STORE_ID
from ..utils import now_iso, utcnow, iso, parse_iso
from ..vmq_client import VmqClient, VmqError
from .merchant_checkout import _settings, _trusted_channel, _valid_url

router = APIRouter()
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS payment_listener_devices (
 store_id TEXT PRIMARY KEY, device_id TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
 paired_at TEXT NOT NULL, paired_by TEXT NOT NULL, last_heartbeat TEXT, vmq_heartbeat TEXT,
 connected INTEGER NOT NULL DEFAULT 0, local_review INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS payment_listener_pair_codes (
 code_hash TEXT PRIMARY KEY, store_id TEXT NOT NULL UNIQUE,
 manager_id TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payment_listener_resolutions (
 store_id TEXT NOT NULL, device_id TEXT NOT NULL, event_id TEXT NOT NULL,
 actor TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY(store_id,device_id,event_id)
);
CREATE TABLE IF NOT EXISTS payment_listener_audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, store_id TEXT NOT NULL, actor TEXT NOT NULL,
 action TEXT NOT NULL, created_at TEXT NOT NULL
);
"""

class HeartbeatBody(BaseModel):
    needsReview: bool = False

class PairBody(BaseModel):
    code: str = Field(min_length=20, max_length=100)

class ResolveBody(BaseModel):
    deviceId: str = Field(min_length=32, max_length=32, pattern=r'^[0-9a-f]{32}$')
    reason: str = Field(min_length=1, max_length=500)

class EventBody(BaseModel):
    eventId: str = Field(min_length=32, max_length=32, pattern=r'^[0-9a-f]{32}$')
    channel: StrictInt
    amountCents: StrictInt


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def listener_config(store_id):
    """A connection-only deployment can report heartbeat without enabling payment."""
    settings = _settings(store_id)
    if settings:
        return settings
    if store_id == TEST_STORE_ID or os.environ.get('SOMNIA_VMQ_STORE_ID', '').strip() != store_id:
        return None
    base = os.environ.get('SOMNIA_VMQ_BASE_URL', '').strip()
    secret = os.environ.get('SOMNIA_VMQ_SECRET', '').strip()
    if not secret or not _valid_url(base):
        return None
    return {'base_url': base, 'secret': secret}


def manager_store(staff):
    if staff['store_id'] == TEST_STORE_ID:
        raise ApiError(E_FORBIDDEN, '测试门店禁止真实收款监听')
    return staff['store_id']


def require_secure(request: Request):
    # Deploy behind a trusted TLS proxy; do not trust arbitrary forwarded headers.
    if request.url.scheme != 'https':
        raise ApiError(E_FORBIDDEN, '监听授权和上报必须使用 HTTPS')


def device(request):
    token = _bearer(request)
    if not token or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        raise ApiError(E_AUTH, '设备凭据无效')
    row = db.query_one('SELECT * FROM payment_listener_devices WHERE token_hash=?', (digest(token),))
    if not row or row['store_id'] == TEST_STORE_ID:
        raise ApiError(E_AUTH, '设备凭据无效或已撤销')
    return row


@router.post('/merchant/payment-listener/pair-code', dependencies=[Depends(require_secure)])
def create_pair_code(staff=Depends(require_merchant)):
    store_id = manager_store(staff)
    code = secrets.token_urlsafe(18)
    with _lock, db.write() as conn:
        conn.execute('DELETE FROM payment_listener_pair_codes WHERE store_id=?', (store_id,))
        conn.execute('INSERT INTO payment_listener_pair_codes VALUES (?,?,?,?)',
                     (digest(code), store_id, staff['id'], iso(utcnow() + timedelta(minutes=5))))
        conn.execute('INSERT INTO payment_listener_audit (store_id,actor,action,created_at) VALUES (?,?,?,?)',
                     (store_id, staff['id'], 'pair_code_created', now_iso()))
    return ok({'code': code, 'expiresIn': 300})


@router.post('/merchant/payment-listener/authorize', dependencies=[Depends(require_secure)])
def authorize_current_device(staff=Depends(require_merchant)):
    """Issue a device-only credential to the currently authenticated manager."""
    store_id = manager_store(staff)
    token = secrets.token_urlsafe(32)
    device_id = secrets.token_hex(16)
    with _lock, db.write() as conn:
        conn.execute('DELETE FROM payment_listener_pair_codes WHERE store_id=?', (store_id,))
        conn.execute('DELETE FROM payment_listener_devices WHERE store_id=?', (store_id,))
        conn.execute('INSERT INTO payment_listener_devices (store_id,device_id,token_hash,paired_at,paired_by) VALUES (?,?,?,?,?)',
                     (store_id, device_id, digest(token), now_iso(), staff['id']))
        conn.execute('INSERT INTO payment_listener_audit (store_id,actor,action,created_at) VALUES (?,?,?,?)',
                     (store_id, staff['id'], 'device_authorized_or_replaced', now_iso()))
    return ok({'deviceToken': token, 'deviceId': device_id})


@router.post('/payment-listener/pair', dependencies=[Depends(require_secure)])
def pair(body: PairBody):
    token = secrets.token_urlsafe(32)
    device_id = secrets.token_hex(16)
    with _lock, db.write() as conn:
        row = conn.execute('SELECT * FROM payment_listener_pair_codes WHERE code_hash=?', (digest(body.code),)).fetchone()
        if not row or row['store_id'] == TEST_STORE_ID or parse_iso(row['expires_at']) <= utcnow():
            raise ApiError(E_AUTH, '配对码无效或已过期')
        conn.execute('DELETE FROM payment_listener_pair_codes WHERE store_id=?', (row['store_id'],))
        conn.execute('DELETE FROM payment_listener_devices WHERE store_id=?', (row['store_id'],))
        conn.execute('INSERT INTO payment_listener_devices (store_id,device_id,token_hash,paired_at,paired_by) VALUES (?,?,?,?,?)',
                     (row['store_id'], device_id, digest(token), now_iso(), row['manager_id']))
        conn.execute('INSERT INTO payment_listener_audit (store_id,actor,action,created_at) VALUES (?,?,?,?)',
                     (row['store_id'], row['manager_id'], 'device_paired_or_replaced', now_iso()))
    return ok({'deviceToken': token})


@router.post('/merchant/payment-listener/revoke')
def revoke(staff=Depends(require_merchant)):
    store_id = manager_store(staff)
    with _lock, db.write() as conn:
        conn.execute('DELETE FROM payment_listener_pair_codes WHERE store_id=?', (store_id,))
        conn.execute('DELETE FROM payment_listener_devices WHERE store_id=?', (store_id,))
        conn.execute('INSERT INTO payment_listener_audit (store_id,actor,action,created_at) VALUES (?,?,?,?)',
                     (store_id, staff['id'], 'device_revoked', now_iso()))
    return ok()


@router.post('/payment-listener/heartbeat', dependencies=[Depends(require_secure)])
def heartbeat(request: Request, body: HeartbeatBody = None):
    with _lock:
        row = device(request)
        with db.write() as conn:
            conn.execute('UPDATE payment_listener_devices SET connected=1,last_heartbeat=?,local_review=? WHERE store_id=? AND device_id=?',
                         (now_iso(), int(body.needsReview) if body else 0, row['store_id'], row['device_id']))
        config = listener_config(row['store_id'])
        reachable = False
        if config:
            try:
                VmqClient(config['base_url'], config['secret']).listener_heartbeat()
                reachable = True
            except (VmqError, ValueError):
                pass
        with db.write() as conn:
            conn.execute('UPDATE payment_listener_devices SET vmq_heartbeat=? WHERE store_id=? AND device_id=?',
                         (now_iso() if reachable else None, row['store_id'], row['device_id']))
        return ok({'vmqReachable': reachable})


@router.post('/payment-listener/disconnect', dependencies=[Depends(require_secure)])
def disconnect(request: Request):
    with _lock:
        row = device(request)
        with db.write() as conn:
            conn.execute('UPDATE payment_listener_devices SET connected=0 WHERE store_id=? AND device_id=?',
                         (row['store_id'], row['device_id']))
    return ok()


@router.post('/payment-listener/events', dependencies=[Depends(require_secure)])
def event(body: EventBody, request: Request):
    if body.channel not in (1, 2) or not 0 < body.amountCents <= 9223372036854775807:
        raise ApiError(E_PARAM, '收款线索无效')
    with _lock:
        row = device(request)
        last = parse_iso(row['last_heartbeat']) if row['last_heartbeat'] else None
        if not row['connected'] or not last or not 0 <= (utcnow() - last).total_seconds() <= 90:
            raise ApiError(E_STATUS_CONFLICT, '监听连接已过期，请重新连接')
        if row['local_review']:
            raise ApiError(E_STATUS_CONFLICT, '设备存在待核对线索')
        config = _settings(row['store_id'])
        if not _trusted_channel(row['store_id'], config, body.channel):
            raise ApiError(E_STATUS_CONFLICT, '收款渠道尚未核验')
        with db.write() as conn:
            try:
                created = inbox.receive(conn, row['store_id'], row['device_id'], body.eventId,
                                        body.channel, body.amountCents, now_iso())
            except (ValueError, inbox.EventConflict):
                raise ApiError(E_STATUS_CONFLICT, '事件标识或内容无效')
        with db.write() as conn:
            resolved = conn.execute('SELECT 1 FROM payment_listener_resolutions WHERE store_id=? AND device_id=? AND event_id=?', (row['store_id'], row['device_id'], body.eventId)).fetchone()
            claimed = False if resolved else inbox.claim(conn, row['store_id'], row['device_id'], body.eventId, now_iso())
            timestamp = inbox.next_dispatch_millis(conn) if claimed else None
            if claimed and timestamp is None:
                inbox.finish(conn, row['store_id'], row['device_id'], body.eventId, now_iso(), False)
                claimed = False
        if claimed:
            success = False
            try:
                VmqClient(config['base_url'], config['secret']).listener_push(body.channel, body.amountCents, timestamp_ms=timestamp)
                success = True
            except (VmqError, ValueError):
                pass
            with db.write() as conn:
                inbox.finish(conn, row['store_id'], row['device_id'], body.eventId, now_iso(), success)
        return ok({'accepted': True})


@router.get('/merchant/payment-listener/status')
def status(staff=Depends(require_merchant)):
    if staff['store_id'] == TEST_STORE_ID:
        return ok({'state': 'test_store'})
    row = db.query_one('SELECT * FROM payment_listener_devices WHERE store_id=?', (staff['store_id'],))
    pending = db.query_one("SELECT 1 FROM payment_listener_events e WHERE e.store_id=? AND e.state IN ('received','sending','review') AND NOT EXISTS (SELECT 1 FROM payment_listener_resolutions r WHERE r.store_id=e.store_id AND r.device_id=e.device_id AND r.event_id=e.event_id) LIMIT 1", (staff['store_id'],))
    device_id = row['device_id'] if row else None
    if pending or (row and row['local_review']):
        return ok({'state': 'review', 'deviceId': device_id})
    if not row:
        return ok({'state': 'unpaired'})
    last = parse_iso(row['last_heartbeat']) if row['last_heartbeat'] else None
    if not row['connected'] or not last or not 0 <= (utcnow() - last).total_seconds() <= 90:
        return ok({'state': 'offline', 'deviceId': device_id})
    vmq_last = parse_iso(row['vmq_heartbeat']) if row['vmq_heartbeat'] else None
    if not vmq_last or not 0 <= (utcnow() - vmq_last).total_seconds() <= 90:
        return ok({'state': 'vmq_unavailable', 'deviceId': device_id})
    config = listener_config(staff['store_id'])
    if not config:
        return ok({'state': 'vmq_unavailable', 'deviceId': device_id})
    try:
        remote = VmqClient(config['base_url'], config['secret']).state()
        last_remote = int(remote.get('lastheart', '0'))
        from time import time
        if remote.get('state') != '1' or not 0 <= int(time() * 1000) - last_remote <= 90000:
            return ok({'state': 'vmq_unavailable', 'deviceId': device_id})
    except (VmqError, ValueError, TypeError, AttributeError):
        return ok({'state': 'vmq_unavailable', 'deviceId': device_id})
    return ok({'state': 'online', 'deviceId': device_id})


@router.get('/merchant/payment-listener/events')
def list_events(staff=Depends(require_merchant)):
    store_id = manager_store(staff)
    rows = db.query_all("SELECT e.device_id,e.event_id,e.channel,e.amount_cents,e.created_at,e.state,r.reason AS resolution FROM payment_listener_events e LEFT JOIN payment_listener_resolutions r ON r.store_id=e.store_id AND r.device_id=e.device_id AND r.event_id=e.event_id WHERE e.store_id=? ORDER BY e.created_at DESC LIMIT 100", (store_id,))
    return ok({'list': [dict(row) for row in rows]})


@router.post('/merchant/payment-listener/events/{event_id}/resolve')
def resolve_event(event_id: str, body: ResolveBody, staff=Depends(require_merchant)):
    store_id = manager_store(staff)
    reason = body.reason.strip()
    if not re.fullmatch(r'[0-9a-f]{32}', event_id) or not reason:
        raise ApiError(E_PARAM, '请填写核对结果')
    with _lock, db.write() as conn:
        row = conn.execute("SELECT state FROM payment_listener_events WHERE store_id=? AND device_id=? AND event_id=?", (store_id, body.deviceId, event_id)).fetchone()
        if not row or row['state'] not in ('received', 'review'):
            raise ApiError(E_STATUS_CONFLICT, '该事件不能标记为已核对')
        conn.execute('INSERT OR IGNORE INTO payment_listener_resolutions VALUES (?,?,?,?,?,?)',
                     (store_id, body.deviceId, event_id, staff['id'], reason, now_iso()))
    return ok()

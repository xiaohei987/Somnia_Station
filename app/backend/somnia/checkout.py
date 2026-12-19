"""Transactional table checkout primitives.

Network calls must happen outside db.write(); an uncertain remote result must
remain reserved in 'review'. No gateway result alone confirms an order.
"""
from __future__ import annotations

import json
import hashlib
import hmac
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from . import db, vmq_protocol
from .errors import ApiError, E_FORBIDDEN, E_NOT_FOUND, E_PARAM, E_STATUS_CONFLICT
from .utils import iso, now_iso


def _audit(conn, checkout_id, event, actor, detail, at):
    conn.execute("INSERT INTO checkout_audit (checkout_id,event,actor,detail,created_at) VALUES (?,?,?,?,?)",
                 (checkout_id, event, actor, detail, at))


def _existing_live_checkout(conn, store_id, table_id):
    """One live checkout per table (backend-0003): orders span table sessions, so a
    session-scoped lock could let two sessions reserve the same orders. A review
    row whose external payment order was verified closed (cannot be paid) is not
    live: a replacement may be created on the table or the bill-call path alike."""
    return conn.execute("SELECT * FROM table_checkouts WHERE store_id=? AND table_id=?"
                        " AND (state IN ('creating', 'waiting') OR (state='review' AND external_closed_at IS NULL))", (store_id, table_id)).fetchone()


def _release_replaced_snapshots(conn, store_id, table_id, actor, now):
    """Verified-closed review rows on this table release their order snapshot locks
    and the per-amount reservation: the external payment order was verified closed
    (it can no longer be paid), so a same-channel same-amount replacement cannot be
    double-charged by it. The rows themselves stay in review for reconciliation."""
    replaced = conn.execute("SELECT id FROM table_checkouts WHERE store_id=? AND table_id=?"
                            " AND state='review' AND external_closed_at IS NOT NULL", (store_id, table_id)).fetchall()
    for row in replaced:
        conn.execute("UPDATE table_checkouts SET amount_reserved=0 WHERE id=? AND amount_reserved=1", (row['id'],))
        conn.execute('UPDATE checkout_orders SET locked=0 WHERE checkout_id=?', (row['id'],))
        _audit(conn, row['id'], 'snapshot_released_for_replacement', actor, '', now)
    return len(replaced)


def _reservable_orders(conn, store_id, table_id):
    """backend-0003：按桌台聚合全部未收款堂食 vmq 单，不再绑定单一会话——顾客重新
    扫码/换设备会产生新会话，旧会话下的订单若按 session 过滤将对结算永久不可见。"""
    return conn.execute("SELECT * FROM orders WHERE store_id=? AND table_id=?"
                        " AND dining_type='dine_in' AND payment_origin='vmq' AND paid_at IS NULL"
                        " AND status NOT IN ('cancelled','pending_pay') ORDER BY created_at,id", (store_id, table_id)).fetchall()


def enable_vmq_settlement(conn, store_id):
    """backend-0003：门店启用桌台结算（收款码核验通过切换 payment_mode）时，把启用前
    遗留的未收款堂食单补标为 vmq 归属，使其进入桌台结算范围。已收款与已取消订单不回填
    （F-M010：切换模式不能将历史已收款订单重新结算）。返回补标订单数。"""
    cur = conn.execute(
        "UPDATE orders SET payment_origin='vmq' WHERE store_id=? AND dining_type='dine_in'"
        " AND payment_origin!='vmq' AND paid_at IS NULL AND status NOT IN ('cancelled')", (store_id,))
    return cur.rowcount


def _insert_reservation(conn, store_id, table_id, session_id, call_id, account_id, channel, total, actor, now):
    checkout_id = 'co_' + uuid.uuid4().hex
    try:
        conn.execute("INSERT INTO table_checkouts (id,store_id,table_id,session_id,call_id,account_id,channel,total_cents,state,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)", (checkout_id, store_id, table_id, session_id, call_id, account_id, channel, total, 'creating', now))
        for order in _reservable_orders(conn, store_id, table_id):
            items = [dict(item) for item in conn.execute('SELECT * FROM order_items WHERE order_id=? ORDER BY id', (order['id'],))]
            conn.execute('INSERT INTO checkout_orders (checkout_id,order_id,order_no,total_cents,items_json) VALUES (?,?,?,?,?)', (checkout_id, order['id'], order['no'], order['total_cents'], json.dumps(items, ensure_ascii=False)))
    except sqlite3.IntegrityError:
        raise ApiError(E_STATUS_CONFLICT, '同渠道同金额或订单已有结算，请等待或由商家核对')
    _audit(conn, checkout_id, 'reserved', actor, '', now)
    return {**dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone()), '_created': True}


def _validate_channel_settings(conn, store_id, channel, account_id, expected_settings):
    if conn.execute('SELECT 1 FROM retired_payment_accounts WHERE account_id=? AND channel=?', (account_id, channel)).fetchone():
        raise ApiError(E_STATUS_CONFLICT, '该收款账号已隔离停用，请配置新的收款账号')
    if expected_settings is not None:
        settings = conn.execute('SELECT * FROM vmq_settings WHERE store_id=?', (store_id,)).fetchone()
        if not settings or any(settings[k] != expected_settings[k] for k in ('updated_at', 'base_url', 'secret', 'account_id')):
            raise ApiError(E_STATUS_CONFLICT, '收款配置已变化，请刷新重试')
        enabled, verified = ('wechat_enabled', 'wechat_verified') if channel == 1 else ('alipay_enabled', 'alipay_verified')
        if not settings[enabled] or not settings[verified]:
            raise ApiError(E_STATUS_CONFLICT, '渠道尚未配置或收款码未同步')


def reserve(store_id, call_id, account_id, channel, actor, expected_settings=None):
    """Reserve a frozen set before creating a remote order; repeated calls recover it."""
    if not account_id or isinstance(channel, bool) or channel not in (1, 2):
        raise ApiError(E_PARAM, '收款账号或渠道无效')
    now = now_iso()
    with db.write() as conn:
        _validate_channel_settings(conn, store_id, channel, account_id, expected_settings)
        call = conn.execute("SELECT * FROM service_calls WHERE id=? AND store_id=? AND kind='bill'", (call_id, store_id)).fetchone()
        if not call:
            raise ApiError(E_NOT_FOUND, '结账呼叫不存在')
        existing = _existing_live_checkout(conn, store_id, call['table_id'])
        if existing:
            return {**dict(existing), '_created': False}
        if call['status'] != 'pending':
            raise ApiError(E_STATUS_CONFLICT, '该结账呼叫已处理')
        _release_replaced_snapshots(conn, store_id, call['table_id'], actor, now)
        orders = _reservable_orders(conn, store_id, call['table_id'])
        if not orders:
            raise ApiError(E_STATUS_CONFLICT, '当前会话没有可结算订单')
        total = sum(row['total_cents'] for row in orders)
        if total <= 0:
            raise ApiError(E_STATUS_CONFLICT, '应收金额必须大于零')
        return _insert_reservation(conn, store_id, call['table_id'], call['session_id'], call_id, account_id, channel, total, actor, now)


def reserve_direct(store_id, table_id, session_id, account_id, channel, actor, expected_settings=None):
    """Merchant-initiated table checkout without a bill call (F-M014).

    A direct checkout has no call binding. Once the table balance is cleared,
    _confirm resolves outstanding bill calls for the table. ``session_id`` is the
    triggering table session, recorded for audit only — order selection and the
    live-checkout lock are table-scoped (backend-0003). A table whose live
    checkout was verified closed may start a replacement on either path: that
    checkout's external payment order can no longer be paid, so its order
    snapshot locks are released for the replacement while the row itself stays
    in review for the merchant's reconciliation.
    """
    if not account_id or isinstance(channel, bool) or channel not in (1, 2):
        raise ApiError(E_PARAM, '收款账号或渠道无效')
    now = now_iso()
    with db.write() as conn:
        _validate_channel_settings(conn, store_id, channel, account_id, expected_settings)
        existing = _existing_live_checkout(conn, store_id, table_id)
        if existing:
            return {**dict(existing), '_created': False}
        _release_replaced_snapshots(conn, store_id, table_id, actor, now)
        orders = _reservable_orders(conn, store_id, table_id)
        if not orders:
            raise ApiError(E_STATUS_CONFLICT, '当前会话没有可结算订单')
        total = sum(row['total_cents'] for row in orders)
        if total <= 0:
            raise ApiError(E_STATUS_CONFLICT, '应收金额必须大于零')
        return _insert_reservation(conn, store_id, table_id, session_id, '', account_id, channel, total, actor, now)


def record_creation(store_id, checkout_id, result, expected_code_digest=None):
    """Apply a Vmq create response only once, without ever exposing a changed price."""
    now = now_iso()
    with db.write() as conn:
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '结算单不存在')
        if row['state'] != 'creating':
            # A callback can arrive during create. Preserve its matching remote
            # identifier for later reconciliation without showing a QR code.
            if row['state'] == 'review' and not row['external_order_id'] and isinstance(result, dict):
                external = result.get('orderId')
                if result.get('payId') == checkout_id and isinstance(external, str) and 0 < len(external) <= 100:
                    conn.execute('UPDATE table_checkouts SET external_order_id=? WHERE id=?', (external, checkout_id))
                    row = conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone()
            return dict(row)
        external_id = result.get('orderId') if isinstance(result, dict) else None
        valid = False
        expires_at = None
        try:
            valid = (isinstance(external_id, str) and 0 < len(external_id) <= 100
                     and result.get('payId') == checkout_id and result.get('payType') == row['channel']
                     and result.get('state') == 0 and result.get('isAuto') in (0, 1)
                     and isinstance(result.get('payUrl'), str) and 0 < len(result['payUrl']) <= 4096
                     and vmq_protocol.yuan_to_cents(str(result['price'])) == row['total_cents']
                     and vmq_protocol.yuan_to_cents(str(result['reallyPrice'])) == row['total_cents']
                     and type(result.get('date')) is int and type(result.get('timeOut')) is int
                     and 1 <= result['timeOut'] <= 1440)
            if valid:
                if expected_code_digest is not None:
                    valid = bool(expected_code_digest and hmac.compare_digest(hashlib.sha256(result['payUrl'].encode('utf-8')).hexdigest(), expected_code_digest))
                expires_at = iso(datetime.fromtimestamp(result['date'] / 1000, timezone.utc) + timedelta(minutes=result['timeOut']))
                valid = valid and expires_at > now
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            valid = False
        if valid:
            conn.execute("UPDATE table_checkouts SET state='waiting',external_order_id=?,external_expires_at=?,pay_url=?,manual_amount=? WHERE id=?", (external_id, expires_at, result['payUrl'], result['isAuto'], checkout_id))
            _audit(conn, checkout_id, 'remote_created', 'vmq', '', now)
        else:
            # Even a rejected or malformed response may follow successful remote creation.
            conn.execute("UPDATE table_checkouts SET state='review',external_order_id=? WHERE id=?", (external_id if isinstance(external_id, str) and len(external_id) <= 100 else None, checkout_id))
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,created_at) VALUES (?,?,?,?)', (store_id, checkout_id, 'create_result_unverified', now))
        return dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone())


def mark_creation_unknown(store_id, checkout_id):
    """A timeout, restart or transport error never permits immediate replacement."""
    now = now_iso()
    with db.write() as conn:
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '结算单不存在')
        if row['state'] == 'creating':
            conn.execute("UPDATE table_checkouts SET state='review' WHERE id=?", (checkout_id,))
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,created_at) VALUES (?,?,?,?)', (store_id, checkout_id, 'create_result_unknown', now))
        return dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone())


def recover_interrupted_creations():
    """On process startup, remote create outcomes may have been lost."""
    now = now_iso()
    with db.write() as conn:
        rows = conn.execute("SELECT id,store_id FROM table_checkouts WHERE state='creating'").fetchall()
        for row in rows:
            conn.execute("UPDATE table_checkouts SET state='review' WHERE id=?", (row['id'],))
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,created_at) VALUES (?,?,?,?)', (row['store_id'], row['id'], 'process_interrupted', now))
        return len(rows)


def expire_if_needed(store_id, checkout_id):
    now = now_iso()
    with db.write() as conn:
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '结算单不存在')
        if row['state'] == 'waiting' and row['external_expires_at'] and row['external_expires_at'] <= now:
            conn.execute("UPDATE table_checkouts SET state='review' WHERE id=?", (checkout_id,))
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,created_at) VALUES (?,?,?,?)', (store_id, checkout_id, 'external_timeout', now))
            row = conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone()
        return dict(row)


def begin_closure(store_id, checkout_id, actor):
    """Hide payment code before any remote request; never release reservations."""
    now = now_iso()
    with db.write() as conn:
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '结算单不存在')
        if row['state'] == 'closed' or (row['state'] == 'paid' and row['confirmation_source'] != 'manual'):
            raise ApiError(E_STATUS_CONFLICT, '该结算单不需要关闭')
        if row['state'] == 'creating':
            raise ApiError(E_STATUS_CONFLICT, '正在创建支付单，请稍后刷新核对')
        if row['state'] == 'waiting':
            conn.execute("UPDATE table_checkouts SET state='review' WHERE id=?", (checkout_id,))
        _audit(conn, checkout_id, 'closure_requested', actor, '', now)
        return dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone())


def record_closure_result(store_id, checkout_id, actor, external_id, verified):
    now = now_iso()
    with db.write() as conn:
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '结算单不存在')
        if row['state'] not in ('review', 'paid'):
            raise ApiError(E_STATUS_CONFLICT, '结算状态已变化，请刷新核对')
        if row['external_order_id'] and external_id != row['external_order_id']:
            raise ApiError(E_STATUS_CONFLICT, '外部订单号不一致')
        if verified:
            conn.execute('UPDATE table_checkouts SET external_order_id=?,external_closed_at=? WHERE id=?', (external_id, now, checkout_id))
            _audit(conn, checkout_id, 'external_closed', actor, external_id, now)
        else:
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,created_at) VALUES (?,?,?,?)', (store_id, checkout_id, 'closure_result_unknown', now))
            _audit(conn, checkout_id, 'closure_unverified', actor, '', now)
        return dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone())


def record_remote_probe(store_id, checkout_id, actor, remote_state):
    """A remote query is not a signed payment notification and cannot book revenue."""
    now = now_iso()
    with db.write() as conn:
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '结算单不存在')
        if row['state'] not in ('waiting', 'review'):
            return dict(row)
        if remote_state == 0:
            _audit(conn, checkout_id, 'remote_still_waiting', actor, '', now)
        else:
            kind = 'remote_paid_without_confirmation' if remote_state in (1, 2) else 'remote_closed' if remote_state == -1 else 'remote_status_unknown'
            conn.execute("UPDATE table_checkouts SET state='review',external_closed_at=CASE WHEN ?=-1 THEN ? ELSE external_closed_at END WHERE id=?", (remote_state, now, checkout_id))
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,created_at) VALUES (?,?,?,?)', (store_id, checkout_id, kind, now))
            _audit(conn, checkout_id, 'remote_status_checked', actor, kind, now)
        return dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone())


def reconcile_closed(store_id, checkout_id, staff_id, reason, isolated):
    """Retire the entire channel account before releasing the old amount."""
    reason = (reason or '').strip()
    if not reason or len(reason) > 500 or isolated is not True:
        raise ApiError(E_PARAM, '请确认原渠道收款账号已停用隔离并填写实际到账核对结果')
    now = now_iso()
    with db.write() as conn:
        if not conn.execute('SELECT 1 FROM staff WHERE id=? AND store_id=? AND active=1', (staff_id, store_id)).fetchone():
            raise ApiError(E_FORBIDDEN, '仅登录商家可完成核对')
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '结算单不存在')
        if row['state'] in ('closed', 'paid') and row['isolation_confirmed_at']:
            return dict(row)
        if row['state'] not in ('review', 'paid') or not row['external_closed_at']:
            raise ApiError(E_STATUS_CONFLICT, '尚未确认外部支付单关闭，不能完成核对')
        other = conn.execute("SELECT 1 FROM table_checkouts WHERE account_id=? AND channel=? AND id!=? AND (state IN ('creating','waiting') OR (state='review' AND external_closed_at IS NULL)) LIMIT 1", (row['account_id'], row['channel'], checkout_id)).fetchone()
        if other:
            raise ApiError(E_STATUS_CONFLICT, '该收款账号还有其他未完成结算，请先核对处理')
        conn.execute('INSERT OR IGNORE INTO retired_payment_accounts (account_id,channel,retired_at,retired_by,reason) VALUES (?,?,?,?,?)', (row['account_id'], row['channel'], now, staff_id, reason))
        if row['state'] == 'review':
            conn.execute("UPDATE table_checkouts SET state='closed',isolation_confirmed_at=?,amount_reserved=0 WHERE id=?", (now, checkout_id))
            conn.execute('UPDATE checkout_orders SET locked=0 WHERE checkout_id=?', (checkout_id,))
        elif row['confirmation_source'] == 'manual':
            conn.execute('UPDATE table_checkouts SET isolation_confirmed_at=?,amount_reserved=0 WHERE id=?', (now, checkout_id))
        else:
            raise ApiError(E_STATUS_CONFLICT, '当前结算状态不能执行该操作')
        verified_field, digest_field = ('wechat_verified', 'wechat_digest') if row['channel'] == 1 else ('alipay_verified', 'alipay_digest')
        conn.execute("UPDATE vmq_settings SET %s=0,%s='',updated_at=? WHERE account_id=?" % (verified_field, digest_field), (now, row['account_id']))
        _audit(conn, checkout_id, 'account_reconciled_and_isolated', staff_id, reason, now)
        return dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone())


def confirm_manual(store_id, checkout_id, staff_id, reason=''):
    """Confirm only after explicit merchant verification; preserve the external amount lock.

    变更 013：结算页简化为一键「确认到账」，原因省略时记默认文案；审计链路不变。
    """
    reason = (reason or '').strip() or '商家手动核对到账'
    if len(reason) > 500:
        raise ApiError(E_PARAM, '请填写不超过 500 字的到账核实原因')
    now = now_iso()
    with db.write() as conn:
        if not conn.execute('SELECT 1 FROM staff WHERE id=? AND store_id=? AND active=1', (staff_id, store_id)).fetchone():
            raise ApiError(E_FORBIDDEN, '仅登录商家可人工确认到账')
        return _confirm(conn, store_id, checkout_id, 'manual', staff_id, reason, now)


def process_callback(store_id, fields, key, remote_verified=False):
    """Verify and atomically apply a callback; persist all rejected notifications.

    The route must reject duplicated query parameters before passing fields here.
    False means the caller must not send Vmq's success acknowledgement.
    """
    now = now_iso()
    checkout_id = fields.get('payId', '')
    if not isinstance(checkout_id, str) or len(checkout_id) > 100:
        checkout_id = ''
    details = json.dumps({name: str(fields.get(name, ''))[:100] for name in ('payId', 'param', 'type', 'price', 'reallyPrice')}, ensure_ascii=False)
    with db.write() as conn:
        row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
        kind = None
        verified = vmq_protocol.verify_callback(fields, key)
        if not verified:
            kind = 'invalid_signature_or_fields'
        elif not row:
            kind = 'unknown_checkout'
        elif fields['param'] != checkout_id or int(fields['type']) != row['channel'] or vmq_protocol.yuan_to_cents(fields['price']) != row['total_cents'] or vmq_protocol.yuan_to_cents(fields['reallyPrice']) != row['total_cents']:
            kind = 'identity_channel_or_amount_mismatch'
        elif row['state'] == 'paid' and row['confirmation_source'] == 'automatic':
            return True
        elif row['state'] == 'waiting' and row['external_expires_at'] and row['external_expires_at'] <= now:
            kind = 'late_or_unresolved_payment'
            conn.execute("UPDATE table_checkouts SET state='review' WHERE id=?", (checkout_id,))
        elif row['state'] != 'waiting':
            kind = 'late_or_unresolved_payment'
        elif not remote_verified:
            # Vmq's admin setBd endpoint sends a signed notification for an
            # unpaid order before changing its state. A signature alone cannot
            # distinguish that operation from an actual listener notification.
            kind = 'remote_payment_unverified'
        if kind:
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,details_json,created_at) VALUES (?,?,?,?,?)', (store_id, checkout_id, kind, details, now))
            if row and verified and ((kind == 'identity_channel_or_amount_mismatch' and row['state'] in ('creating', 'waiting')) or (kind == 'late_or_unresolved_payment' and row['state'] == 'creating')):
                conn.execute("UPDATE table_checkouts SET state='review' WHERE id=?", (checkout_id,))
            return False
        try:
            _confirm(conn, store_id, checkout_id, 'automatic', 'vmq', '', now)
        except ApiError:
            conn.execute("UPDATE table_checkouts SET state='review' WHERE id=?", (checkout_id,))
            conn.execute('INSERT INTO checkout_incidents (store_id,checkout_id,kind,details_json,created_at) VALUES (?,?,?,?,?)', (store_id, checkout_id, 'snapshot_conflict', details, now))
            return False
        return True


def _emit_paid_event(conn, store_id, row, source, now):
    """F-M014：结算确认到账时写入 checkout.paid 事件（结算单号、桌台、整数分金额、确认来源），
    供商家端经现有事件游标轮询响铃提醒并刷新收款状态。与确认同事务，重复确认不会重复写入。"""
    table = conn.execute('SELECT name FROM dining_tables WHERE id=? AND store_id=?', (row['table_id'], store_id)).fetchone()
    payload = {'checkoutId': row['id'], 'tableId': row['table_id'],
               'tableName': table['name'] if table else '',
               'totalCents': row['total_cents'], 'channel': row['channel'], 'source': source}
    conn.execute("INSERT INTO events (store_id,type,order_id,payload_json,created_at) VALUES (?,?,?,?,?)",
                 (store_id, 'checkout.paid', '', json.dumps(payload, ensure_ascii=False), now))


def _confirm(conn, store_id, checkout_id, source, actor, reason, now):
    row = conn.execute('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, store_id)).fetchone()
    if not row:
        raise ApiError(E_NOT_FOUND, '结算单不存在')
    if row['state'] == 'paid':
        return dict(row)
    if row['state'] not in ('waiting', 'review'):
        raise ApiError(E_STATUS_CONFLICT, '当前状态不能确认收款')
    orders = conn.execute('SELECT o.*, co.total_cents AS snapshot_total FROM checkout_orders co JOIN orders o ON o.id=co.order_id WHERE co.checkout_id=? AND co.locked=1', (checkout_id,)).fetchall()
    if not orders or sum(o['snapshot_total'] for o in orders) != row['total_cents']:
        raise ApiError(E_STATUS_CONFLICT, '结算快照不完整，需人工核对')
    if any(o['store_id'] != store_id or o['paid_at'] or o['status'] == 'cancelled' or o['total_cents'] != o['snapshot_total'] for o in orders):
        raise ApiError(E_STATUS_CONFLICT, '订单状态或金额已变化，需人工核对')
    conn.execute("UPDATE table_checkouts SET state='paid',paid_at=?,confirmation_source=?,confirmed_by=?,confirmation_reason=?,amount_reserved=? WHERE id=?", (now, source, actor, reason, 1 if source == 'manual' else 0, checkout_id))
    conn.executemany('UPDATE orders SET paid_at=?,updated_at=? WHERE id=?', [(now, now, order['id']) for order in orders])
    conn.execute('UPDATE checkout_orders SET locked=0 WHERE checkout_id=?', (checkout_id,))
    # 只清除本次结算的订单，保留建单后加菜及独立的打包订单。
    conn.execute("UPDATE orders SET customer_cleared_at=? WHERE customer_cleared_at IS NULL"
                 " AND id IN (SELECT order_id FROM checkout_orders WHERE checkout_id=?)", (now, checkout_id))
    db.sync_table_occupancy(conn, store_id, row['table_id'])
    # 桌台直发和呼叫共享账单。仍有加菜时，只处理本次关联呼叫。
    if _reservable_orders(conn, store_id, row['table_id']):
        conn.execute("UPDATE service_calls SET status='resolved',resolved_at=? WHERE id=? AND store_id=?",
                     (now, row['call_id'], store_id))
    else:
        conn.execute("UPDATE service_calls SET status='resolved',resolved_at=? WHERE store_id=? AND table_id=?"
                     " AND kind='bill' AND status='pending'", (now, store_id, row['table_id']))
    _emit_paid_event(conn, store_id, row, source, now)
    _audit(conn, checkout_id, 'confirmed_' + source, actor, reason, now)
    return dict(conn.execute('SELECT * FROM table_checkouts WHERE id=?', (checkout_id,)).fetchone())

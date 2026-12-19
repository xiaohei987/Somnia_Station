"""Merchant checkout endpoints; Vmq configuration and reconciliation are manager-only."""
from __future__ import annotations

import json
import base64
import binascii
import functools
import threading
import time
import os
import re
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .. import checkout, db, qr, vmq_protocol
from ..deps import require_merchant, _bearer, merchant_from_token
from ..errors import ApiError, E_FORBIDDEN, E_NOT_FOUND, E_PARAM, E_STATUS_CONFLICT, ok
from ..seed import TEST_STORE_ID
from ..utils import now_iso
from ..vmq_client import VmqAdmin, VmqClient, VmqError, VmqSyncUncertain, VmqCodeMismatch, VmqImageInvalid

def _exclude_test_payments(request: Request):
    # Reject before any configuration, external request or payment callback.
    if request.path_params.get('store_id') == TEST_STORE_ID:
        raise ApiError(E_FORBIDDEN, '测试门店禁止真实收款')
    token = _bearer(request)
    if token and merchant_from_token(token)['store_id'] == TEST_STORE_ID:
        raise ApiError(E_FORBIDDEN, '测试门店禁止真实收款')


router = APIRouter(dependencies=[Depends(_exclude_test_payments)])
_configuration_lock = threading.RLock()


def _serialize_configuration(func):
    @functools.wraps(func)
    def locked(*args, **kwargs):
        with _configuration_lock:
            return func(*args, **kwargs)
    return locked


class SettingsBody(BaseModel):
    baseUrl: str = Field(min_length=1, max_length=500)
    callbackBaseUrl: str = Field(min_length=1, max_length=500)
    accountId: str = Field(min_length=1, max_length=100)
    secret: str = Field(default='', max_length=200)
    wechatEnabled: bool = False
    alipayEnabled: bool = False


class StartBody(BaseModel):
    channel: int = Field(ge=1, le=2)


class ConfirmBody(BaseModel):
    reason: str = Field(default='', max_length=500)


class SyncBody(BaseModel):
    adminUser: str = Field(min_length=1, max_length=200)
    adminPassword: str = Field(min_length=1, max_length=200)
    wechatImage: str = Field(default='', max_length=3000000)
    alipayImage: str = Field(default='', max_length=3000000)


class SimpleCodesBody(BaseModel):
    wechatImage: str = Field(default='', max_length=3000000)
    alipayImage: str = Field(default='', max_length=3000000)


class ModeBody(BaseModel):
    enabled: bool


class CloseBody(BaseModel):
    externalOrderId: str = Field(default='', max_length=100)


class ReconcileBody(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    isolated: bool


def _decode_image(value):
    if not value:
        return None
    try:
        image = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise ApiError(E_PARAM, '收款码图片编码无效')
    if not image or len(image) > 2 * 1024 * 1024:
        raise ApiError(E_PARAM, '收款码图片大小需小于 2 MB')
    return image


def _valid_url(value):
    parsed = urlsplit(value)
    return bool(parsed.scheme in ('http', 'https') and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment)


def _settings(store_id):
    return db.query_one('SELECT * FROM vmq_settings WHERE store_id=?', (store_id,))


def _dto(row):
    row = checkout.expire_if_needed(row['store_id'], row['id'])
    orders = db.query_all('SELECT order_id,order_no,total_cents,items_json FROM checkout_orders WHERE checkout_id=? ORDER BY order_no', (row['id'],))
    table = db.query_one('SELECT name FROM dining_tables WHERE id=? AND store_id=?', (row['table_id'], row['store_id']))
    return {'id': row['id'], 'callId': row['call_id'], 'tableName': table['name'] if table else '',
            'channel': row['channel'], 'totalCents': row['total_cents'], 'state': row['state'],
            'manualAmount': bool(row['manual_amount']) if row['manual_amount'] is not None else None,
            'paidAt': row['paid_at'], 'confirmationSource': row['confirmation_source'],
            'externalOrderId': row['external_order_id'], 'externalClosedAt': row['external_closed_at'],
            'isolationConfirmedAt': row['isolation_confirmed_at'],
            'createdAt': row['created_at'],
            'orders': [{'orderId': o['order_id'], 'orderNo': o['order_no'], 'totalCents': o['total_cents'],
                        'items': json.loads(o['items_json'])} for o in orders]}


@router.get('/merchant/vmq/settings')
def settings(staff=Depends(require_merchant)):
    row = _settings(staff['store_id'])
    return ok({'configured': bool(row), 'wechatVerified': _trusted_channel(staff['store_id'], row, 1),
               'alipayVerified': _trusted_channel(staff['store_id'], row, 2)})


@router.put('/merchant/vmq/settings')
@_serialize_configuration
def save_settings(body: SettingsBody, staff=Depends(require_merchant)):
    raise ApiError(E_STATUS_CONFLICT, '连接配置由部署方维护，请使用收款码保存功能')


@router.post('/merchant/vmq/sync-codes')
@_serialize_configuration
def sync_codes(body: SyncBody, staff=Depends(require_merchant)):
    raise ApiError(E_STATUS_CONFLICT, '请使用收款码保存功能')


@router.get('/merchant/vmq/state')
def state(staff=Depends(require_merchant)):
    from .payment_listener import status as listener_status
    result = listener_status(staff)['data']['state']
    messages = {'online': '监听在线', 'unpaired': '尚未配对监听设备',
                'offline': '监听设备离线或权限未开启', 'vmq_unavailable': 'Vmq 连接或监听状态不可用',
                'review': '收款线索待人工核对', 'test_store': '测试门店不支持真实收款'}
    return ok({'online': result == 'online', 'message': messages.get(result, '监听状态不可用')})


@router.put('/merchant/vmq/mode')
@_serialize_configuration
def set_mode(body: ModeBody, staff=Depends(require_merchant)):
    raise ApiError(E_STATUS_CONFLICT, '桌台结算由系统自动启用')


def _deployment(store_id):
    names = ('STORE_ID', 'BASE_URL', 'CALLBACK_BASE_URL', 'ACCOUNT_ID', 'SECRET',
             'ADMIN_USER', 'ADMIN_PASSWORD', 'WECHAT_SHA256', 'ALIPAY_SHA256')
    values = [os.environ.get('SOMNIA_VMQ_' + name, '').strip() for name in names]
    if (not all(values[:7]) or not any(values[-2:]) or values[0] != store_id or not _valid_url(values[1]) or
            not _valid_url(values[2]) or any(d and not re.fullmatch('[0-9a-f]{64}', d) for d in values[-2:])):
        raise ApiError(E_STATUS_CONFLICT, '服务端支付配置缺失或无效，请联系部署人员')
    return values


def _trusted_channel(store_id, row, channel):
    if not row or db.query_one('SELECT 1 FROM vmq_configuration_guard WHERE store_id=?', (store_id,)):
        return False
    try:
        _, base, callback, account, secret, _, _, wx_digest, ali_digest = _deployment(store_id)
    except ApiError:
        return False
    enabled, verified, digest, expected = (('wechat_enabled', 'wechat_verified', 'wechat_digest', wx_digest)
                                            if channel == 1 else
                                            ('alipay_enabled', 'alipay_verified', 'alipay_digest', ali_digest))
    return bool(row['base_url'] == base.rstrip('/') and row['callback_base_url'] == callback.rstrip('/') and
                row['account_id'] == account and row['secret'] == secret and row[enabled] and row[verified] and
                row[digest] == expected and not db.query_one(
                    'SELECT 1 FROM retired_payment_accounts WHERE account_id=? AND channel=?', (account, channel)))


def _trusted_channels(store_id, row):
    config = row or _settings(store_id)
    return [channel for channel in (1, 2) if _trusted_channel(store_id, config, channel)]


def _image_mime(image):
    if image[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png'
    if image[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if image[:6] in (b'GIF87a', b'GIF89a'):
        return 'image/gif'
    if image[:4] == b'RIFF' and image[8:12] == b'WEBP':
        return 'image/webp'
    return 'image/png'


def _latest_table_session(store_id, table_id):
    """桌台会话仍用于结算单的审计归属（触发会话）；订单聚合已按桌台（backend-0003）。"""
    return db.query_one('SELECT * FROM table_sessions WHERE store_id=? AND table_id=? AND revoked=0'
                        ' ORDER BY created_at DESC, id DESC LIMIT 1', (store_id, table_id))


def _checkout_hints(store_id, table_id):
    """backend-0003：预览无可结算订单时给出结构化原因，帮助商家区分
    「确实没有单」与「有单但被结算口径排除」（打包单不参与桌台结算、
    历史订单未归属桌台结算收款模式）。"""
    hints = []
    unpaid_dine_in = db.query_one(
        "SELECT COUNT(*) AS c FROM orders WHERE store_id=? AND table_id=? AND dining_type='dine_in'"
        " AND paid_at IS NULL AND status NOT IN ('cancelled','pending_pay')", (store_id, table_id))['c']
    if unpaid_dine_in == 0:
        # 已收款但仍在制作的订单可能继续占桌。
        settled = db.query_one(
            "SELECT COUNT(*) AS c FROM orders WHERE store_id=? AND table_id=? AND dining_type='dine_in' AND paid_at IS NOT NULL",
            (store_id, table_id))['c']
        if settled:
            hints.append('该桌订单均已收款，无需重复结算')
        else:
            hints.append('当前桌台没有未支付的堂食订单')
    legacy = db.query_one(
        "SELECT COUNT(*) AS c FROM orders WHERE store_id=? AND table_id=? AND dining_type='dine_in'"
        " AND payment_origin!='vmq' AND paid_at IS NULL AND status NOT IN ('cancelled','pending_pay')",
        (store_id, table_id))['c']
    if legacy:
        hints.append('有 %d 笔历史订单未归属桌台结算收款模式（门店启用桌台结算前所下），暂不能合并收款' % legacy)
    takeaway = db.query_one(
        "SELECT COUNT(*) AS c FROM orders WHERE store_id=? AND table_id=? AND dining_type='takeaway'"
        " AND paid_at IS NULL AND status NOT IN ('cancelled')", (store_id, table_id))['c']
    if takeaway:
        hints.append('另有 %d 笔打包自取订单不参与桌台结算，请在订单页处理' % takeaway)
    return hints


def _channel_code_image(store_id, channel):
    row = _settings(store_id)
    if not row:
        return None
    image = row['wechat_image'] if channel == 1 else row['alipay_image']
    if not image:
        return None
    return {'image': base64.b64encode(bytes(image)).decode('ascii'), 'mime': _image_mime(bytes(image))}


def _auto_probe_stale_review(store_id, checkout_id, staff_id):
    """变更 014：外部支付单超时的 review 结算单仍占用「每桌一张活跃结算单」约束，
    且页面（变更 013）不再提供关闭入口，结算读取接口在此顺带按 check-remote 同款
    口径核对远端支付单：已关闭→写 external_closed_at 解锁、可重建结算；仍待付→
    保持锁定（该单仍可被支付）；已付未确认→仅留线索供「确认到账」。不入账、不降低
    确认门槛；远端不可达或身份不符时保持原状。创建结果未知单无外部单号，仍需部署方
    核对，不在自动范围。"""
    row = checkout.expire_if_needed(store_id, checkout_id)
    if not row or row['state'] != 'review' or row['external_closed_at'] or not row['external_order_id']:
        return row
    config = _settings(store_id)
    if not config:
        return row
    remote_state = None
    try:
        remote = VmqClient(config['base_url'], config['secret']).order(row['external_order_id'])
        if vmq_protocol.verify_remote_identity(remote, row, row['external_order_id']):
            remote_state = remote['state']
    except (VmqError, ValueError, TypeError):
        remote_state = None
    if remote_state is None:
        return row
    return checkout.record_remote_probe(store_id, checkout_id, staff_id, remote_state)


@router.get('/merchant/payment-codes')
def payment_codes_status(staff=Depends(require_merchant)):
    row = _settings(staff['store_id'])
    guard = db.query_one('SELECT 1 FROM vmq_configuration_guard WHERE store_id=?', (staff['store_id'],))
    return ok({'wechatVerified': _trusted_channel(staff['store_id'], row, 1),
               'alipayVerified': _trusted_channel(staff['store_id'], row, 2), 'reconciliationRequired': bool(guard)})


@router.put('/merchant/payment-codes')
@_serialize_configuration
def save_payment_codes(body: SimpleCodesBody, staff=Depends(require_merchant)):
    store_id = staff['store_id']
    _, base, callback, account, secret, user, password, wx_digest, ali_digest = _deployment(store_id)
    base, callback = base.rstrip('/'), callback.rstrip('/')
    wx, ali = _decode_image(body.wechatImage), _decode_image(body.alipayImage)
    with db.write() as conn:
        old = conn.execute('SELECT * FROM vmq_settings WHERE store_id=?', (store_id,)).fetchone()
        if old and any(old[key] != val for key, val in (('account_id', account), ('base_url', base),
                                                         ('callback_base_url', callback), ('secret', secret))):
            raise ApiError(E_STATUS_CONFLICT, '既有收款身份或服务配置不一致，请联系部署人员核对迁移')
        if conn.execute('SELECT 1 FROM vmq_settings WHERE store_id<>? AND base_url=?', (store_id, base)).fetchone():
            raise ApiError(E_STATUS_CONFLICT, 'Vmq 服务已绑定其他门店，请联系部署人员')
        if conn.execute('SELECT 1 FROM retired_payment_accounts WHERE account_id=?', (account,)).fetchone():
            raise ApiError(E_STATUS_CONFLICT, '收款账号存在已退役渠道，请联系部署人员核对')
        if conn.execute('SELECT 1 FROM table_checkouts WHERE (store_id=? OR account_id=?) AND amount_reserved=1', (store_id, account)).fetchone():
            raise ApiError(E_STATUS_CONFLICT, '存在未释放的支付单，请先完成核对和隔离')
        if conn.execute('SELECT 1 FROM vmq_configuration_guard WHERE store_id=?', (store_id,)).fetchone():
            raise ApiError(E_STATUS_CONFLICT, '上次同步结果待部署人员核对，请勿重复操作')
        wx_active = bool(wx or (old and old['wechat_digest']))
        ali_active = bool(ali or (old and old['alipay_digest']))
        if not (wx_active or ali_active):
            raise ApiError(E_PARAM, '请至少上传一种收款码')
        if (wx_active and not wx_digest) or (ali_active and not ali_digest):
            raise ApiError(E_STATUS_CONFLICT, '该收款渠道尚未经部署方核验，请联系部署人员')
        if old and ((wx_active and not wx and old['wechat_digest'] != wx_digest) or
                    (ali_active and not ali and old['alipay_digest'] != ali_digest)):
            raise ApiError(E_STATUS_CONFLICT, '已核验的收款码与部署配置不一致，请上传对应渠道图片并联系部署人员')
        conn.execute('INSERT INTO vmq_configuration_guard VALUES (?,?)', (store_id, now_iso()))
        if old:
            conn.execute('UPDATE vmq_settings SET wechat_verified=0,alipay_verified=0,updated_at=? WHERE store_id=?', (now_iso(), store_id))
        else:
            conn.execute('INSERT INTO vmq_settings (store_id,base_url,callback_base_url,account_id,secret,wechat_enabled,alipay_enabled,updated_at) VALUES (?,?,?,?,?,1,1,?)',
                         (store_id, base, callback, account, secret, now_iso()))
    uncertain = True
    try:
        VmqAdmin(base, secret).sync_codes(user, password, wx, ali,
                                        (wx_digest if wx_active else None, ali_digest if ali_active else None))
        uncertain = False  # The write and full readback are confirmed.
        if not state(staff)['data']['online']:
            raise ApiError(E_STATUS_CONFLICT, '收款码已同步，但监听离线；请检查监听后重新保存')
        with db.write() as conn:
            if conn.execute('SELECT 1 FROM retired_payment_accounts WHERE account_id=?', (account,)).fetchone():
                raise ApiError(E_STATUS_CONFLICT, '收款账号已退役，请联系部署人员')
            # 同步留存上传的收款码图片；未更换的渠道保留旧图（对应摘要经上方校验未变）。
            conn.execute('UPDATE vmq_settings SET wechat_enabled=?,alipay_enabled=?,wechat_verified=?,alipay_verified=?,'
                         'wechat_digest=?,alipay_digest=?,wechat_image=COALESCE(?,wechat_image),alipay_image=COALESCE(?,alipay_image),updated_at=? WHERE store_id=?',
                         (int(wx_active), int(ali_active), int(wx_active), int(ali_active),
                          wx_digest if wx_active else '', ali_digest if ali_active else '', wx, ali, now_iso(), store_id))
            conn.execute("UPDATE stores SET payment_mode='vmq',updated_at=? WHERE id=?", (now_iso(), store_id))
            # backend-0003：切换到桌台结算时补标存量未收款堂食单，避免「点单在先、
            # 启用收款在后」的历史订单永久无法结算。
            checkout.enable_vmq_settlement(conn, store_id)
        return ok({'wechatVerified': wx_active, 'alipayVerified': ali_active, 'paymentMode': 'vmq'})
    except VmqSyncUncertain:
        uncertain = True
        raise ApiError(E_STATUS_CONFLICT, '同步结果未知，已暂停渠道；请联系部署人员核对后恢复')
    except VmqCodeMismatch:
        uncertain = False  # Validation failed before the write.
        raise ApiError(E_STATUS_CONFLICT, '收款码与部署方核验的账号不一致，请核对图片或联系部署人员')
    except VmqImageInvalid:
        uncertain = False
        raise ApiError(E_STATUS_CONFLICT, '收款码图片无法识别或解码服务不可用，请检查图片和服务连接后重试')
    except (VmqError, ValueError):
        uncertain = False  # VmqAdmin wraps all uncertain write/readback failures separately.
        raise ApiError(E_STATUS_CONFLICT, '收款码校验或同步失败，请联系部署人员核对账号、图片和连接后重试')
    finally:
        if not uncertain:
            with db.write() as conn:
                conn.execute('DELETE FROM vmq_configuration_guard WHERE store_id=?', (store_id,))


@router.get('/merchant/checkouts/{checkout_id}')
def get_checkout(checkout_id: str, staff=Depends(require_merchant)):
    row = db.query_one('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, staff['store_id']))
    if not row:
        raise ApiError(E_NOT_FOUND, '结算单不存在')
    # 变更 014：读取时顺带核对超时支付单远端状态，解锁后「刷新状态」可见最新口径。
    row = _auto_probe_stale_review(staff['store_id'], checkout_id, staff['id'])
    return ok(_dto(row))


@router.get('/merchant/checkouts/{checkout_id}/qr')
def checkout_qr(checkout_id: str, staff=Depends(require_merchant)):
    row = checkout.expire_if_needed(staff['store_id'], checkout_id)
    if row['state'] != 'waiting' or not row['pay_url']:
        raise ApiError(E_STATUS_CONFLICT, '当前收款码不可用，请核对结算状态')
    if not _trusted_channel(staff['store_id'], _settings(staff['store_id']), row['channel']):
        raise ApiError(E_STATUS_CONFLICT, '收款账号或部署配置未核验，请联系商家核对')
    if not state(staff)['data']['online']:
        raise ApiError(E_STATUS_CONFLICT, '监听离线，请暂停收款并联系商家核对')
    row = checkout.expire_if_needed(staff['store_id'], checkout_id)
    if row['state'] != 'waiting' or not row['pay_url']:
        raise ApiError(E_STATUS_CONFLICT, '结算状态已变化，请刷新后核对')
    try:
        svg = qr.render_svg(row['pay_url'], scale=6, border=4)
    except (ValueError, OverflowError):
        raise ApiError(E_STATUS_CONFLICT, '收款码无法显示，请联系商家核对')
    return ok({'svg': svg})


@router.get('/merchant/checkouts/{checkout_id}/code-image')
def checkout_code_image(checkout_id: str, staff=Depends(require_merchant)):
    """F-M014：留存的上传收款码图片（所见即商家自己的码；变更 014 起所有结算入口
    统一展示，不再限定桌台直发）。守卫与支付码一致；图片缺失或不可用时由商家端
    回退展示结算单收款码。"""
    row = checkout.expire_if_needed(staff['store_id'], checkout_id)
    if row['state'] != 'waiting' or not row['pay_url']:
        raise ApiError(E_STATUS_CONFLICT, '当前收款码不可用，请核对结算状态')
    if not _trusted_channel(staff['store_id'], _settings(staff['store_id']), row['channel']):
        raise ApiError(E_STATUS_CONFLICT, '收款账号或部署配置未核验，请联系商家核对')
    if not state(staff)['data']['online']:
        raise ApiError(E_STATUS_CONFLICT, '监听离线，请暂停收款并联系商家核对')
    row = checkout.expire_if_needed(staff['store_id'], checkout_id)
    if row['state'] != 'waiting' or not row['pay_url']:
        raise ApiError(E_STATUS_CONFLICT, '结算状态已变化，请刷新后核对')
    data = _channel_code_image(staff['store_id'], row['channel'])
    if not data:
        raise ApiError(E_NOT_FOUND, '留存收款码图片不可用，请联系商家重新保存')
    return ok(data)


@router.get('/merchant/checkouts/{checkout_id}/audit')
def checkout_audit(checkout_id: str, staff=Depends(require_merchant)):
    row = db.query_one('SELECT id FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, staff['store_id']))
    if not row:
        raise ApiError(E_NOT_FOUND, '结算单不存在')
    rows = db.query_all('SELECT event,actor,detail,created_at FROM checkout_audit WHERE checkout_id=? ORDER BY id', (checkout_id,))
    return ok({'list': [dict(item) for item in rows]})


@router.get('/merchant/service-calls/{call_id}/checkout')
def get_call_checkout(call_id: str, staff=Depends(require_merchant)):
    call = db.query_one("SELECT * FROM service_calls WHERE id=? AND store_id=? AND kind='bill'", (call_id, staff['store_id']))
    if not call:
        raise ApiError(E_NOT_FOUND, '结账呼叫不存在')
    row = db.query_one("SELECT * FROM table_checkouts WHERE store_id=? AND table_id=?"
                       " AND (state IN ('creating','waiting') OR (state='review' AND external_closed_at IS NULL))"
                       " ORDER BY created_at DESC LIMIT 1", (staff['store_id'], call['table_id']))
    if row:
        # 变更 014：外部超时的结算单先自动核对远端支付单，解锁后直接回到发起收款预览。
        row = _auto_probe_stale_review(staff['store_id'], row['id'], staff['id'])
        if row['state'] in ('creating', 'waiting') or (row['state'] == 'review' and not row['external_closed_at']):
            return ok({'checkout': _dto(row)})
    config = _settings(staff['store_id'])
    channels = []
    if _trusted_channel(staff['store_id'], config, 1):
        channels.append(1)
    if _trusted_channel(staff['store_id'], config, 2):
        channels.append(2)
    # backend-0003：按桌台聚合全部未收款堂食 vmq 单，不再限定呼叫所属会话。
    orders = db.query_all("SELECT * FROM orders WHERE store_id=? AND table_id=? AND dining_type='dine_in' AND payment_origin='vmq' AND paid_at IS NULL AND status NOT IN ('cancelled','pending_pay') ORDER BY created_at,id", (staff['store_id'], call['table_id']))
    from ..serializers import order_dto
    return ok({'checkout': None, 'channels': channels, 'orders': [order_dto(o) for o in orders],
               'totalCents': sum(o['total_cents'] for o in orders),
               'hints': [] if orders else _checkout_hints(staff['store_id'], call['table_id'])})


@router.post('/merchant/service-calls/{call_id}/checkout')
@_serialize_configuration
def start_checkout(call_id: str, body: StartBody, staff=Depends(require_merchant)):
    config = _settings(staff['store_id'])
    if not config:
        raise ApiError(E_STATUS_CONFLICT, '请先配置 Vmq')
    # Returning an existing reservation must work even during a network outage.
    call = db.query_one("SELECT * FROM service_calls WHERE id=? AND store_id=? AND kind='bill'", (call_id, staff['store_id']))
    if not call:
        raise ApiError(E_NOT_FOUND, '结账呼叫不存在')
    existing = db.query_one("SELECT * FROM table_checkouts WHERE store_id=? AND table_id=?"
                            " AND (state IN ('creating','waiting') OR (state='review' AND external_closed_at IS NULL))", (staff['store_id'], call['table_id']))
    if existing:
        return ok(_dto(existing))
    if not _trusted_channel(staff['store_id'], config, body.channel):
        raise ApiError(E_STATUS_CONFLICT, '收款账号或部署配置未核验，请联系商家核对')
    if not state(staff)['data']['online']:
        raise ApiError(E_STATUS_CONFLICT, 'Vmq 监听离线，请检查服务和监听设备')
    reservation = checkout.reserve(staff['store_id'], call_id, config['account_id'], body.channel, staff['id'], config)
    if not reservation['_created']:
        return ok(_dto(reservation))
    notify = config['callback_base_url'] + '/api/v1/vmq/notify/' + quote(staff['store_id'], safe='')
    try:
        result = VmqClient(config['base_url'], config['secret']).create(reservation['id'], body.channel, reservation['total_cents'], notify)
        digest = config['wechat_digest'] if body.channel == 1 else config['alipay_digest']
        row = checkout.record_creation(staff['store_id'], reservation['id'], result, digest)
    except (VmqError, ValueError):
        row = checkout.mark_creation_unknown(staff['store_id'], reservation['id'])
    return ok(_dto(row))


@router.get('/merchant/tables/{table_id}/checkout')
def get_table_checkout(table_id: str, staff=Depends(require_merchant)):
    """F-M014：桌台直发结算预览。有活跃结算单时返回之；否则返回渠道列表、
    该桌全部可结算订单（按桌台聚合，backend-0003）及应收合计；无可结算订单时
    附带 hints 说明原因。"""
    table = db.query_one('SELECT * FROM dining_tables WHERE id=? AND store_id=?', (table_id, staff['store_id']))
    if not table:
        raise ApiError(E_NOT_FOUND, '桌台不存在')
    row = db.query_one("SELECT * FROM table_checkouts WHERE store_id=? AND table_id=?"
                       " AND (state IN ('creating', 'waiting') OR (state='review' AND external_closed_at IS NULL))"
                       " ORDER BY created_at DESC LIMIT 1", (staff['store_id'], table_id))
    if row:
        # 变更 014：外部超时的结算单先自动核对远端支付单，解锁后直接回到发起收款预览。
        row = _auto_probe_stale_review(staff['store_id'], row['id'], staff['id'])
        if row['state'] in ('creating', 'waiting') or (row['state'] == 'review' and not row['external_closed_at']):
            return ok({'checkout': _dto(row)})
    session = _latest_table_session(staff['store_id'], table_id)
    if not session:
        raise ApiError(E_STATUS_CONFLICT, '当前桌台没有活跃会话，无法发起结算')
    orders = db.query_all("SELECT * FROM orders WHERE store_id=? AND table_id=? AND dining_type='dine_in'"
                          " AND payment_origin='vmq' AND paid_at IS NULL AND status NOT IN ('cancelled','pending_pay') ORDER BY created_at,id",
                          (staff['store_id'], table_id))
    from ..serializers import order_dto
    return ok({'checkout': None, 'channels': _trusted_channels(staff['store_id'], None),
               'orders': [order_dto(o) for o in orders],
               'totalCents': sum(o['total_cents'] for o in orders), 'tableName': table['name'],
               'hints': [] if orders else _checkout_hints(staff['store_id'], table_id)})


@router.post('/merchant/tables/{table_id}/checkout')
@_serialize_configuration
def start_table_checkout(table_id: str, body: StartBody, staff=Depends(require_merchant)):
    """F-M014：桌台直发结算。复用结算域逻辑（快照、同额互斥、Vmq 建单与创建结果校验），
    结算单不关联结账呼叫（call_id 空哨兵）；已核验关闭的结算单允许以另一渠道重建。"""
    config = _settings(staff['store_id'])
    if not config:
        raise ApiError(E_STATUS_CONFLICT, '请先配置 Vmq')
    table = db.query_one('SELECT * FROM dining_tables WHERE id=? AND store_id=?', (table_id, staff['store_id']))
    if not table:
        raise ApiError(E_NOT_FOUND, '桌台不存在')
    session = _latest_table_session(staff['store_id'], table_id)
    if not session:
        raise ApiError(E_STATUS_CONFLICT, '当前桌台没有活跃会话，无法发起结算')
    # Returning an existing reservation must work even during a network outage.
    row = db.query_one("SELECT * FROM table_checkouts WHERE store_id=? AND table_id=?"
                       " AND (state IN ('creating', 'waiting') OR (state='review' AND external_closed_at IS NULL))"
                       " ORDER BY created_at DESC LIMIT 1", (staff['store_id'], table_id))
    if row:
        return ok(_dto(row))
    if not _trusted_channel(staff['store_id'], config, body.channel):
        raise ApiError(E_STATUS_CONFLICT, '收款账号或部署配置未核验，请联系商家核对')
    if not state(staff)['data']['online']:
        raise ApiError(E_STATUS_CONFLICT, 'Vmq 监听离线，请检查服务和监听设备')
    reservation = checkout.reserve_direct(staff['store_id'], table_id, session['id'], config['account_id'], body.channel, staff['id'], config)
    if not reservation['_created']:
        return ok(_dto(reservation))
    notify = config['callback_base_url'] + '/api/v1/vmq/notify/' + quote(staff['store_id'], safe='')
    try:
        result = VmqClient(config['base_url'], config['secret']).create(reservation['id'], body.channel, reservation['total_cents'], notify)
        digest = config['wechat_digest'] if body.channel == 1 else config['alipay_digest']
        row = checkout.record_creation(staff['store_id'], reservation['id'], result, digest)
    except (VmqError, ValueError):
        row = checkout.mark_creation_unknown(staff['store_id'], reservation['id'])
    return ok(_dto(row))


@router.post('/merchant/checkouts/{checkout_id}/confirm')
def confirm(checkout_id: str, body: ConfirmBody, staff=Depends(require_merchant)):
    return ok(_dto(checkout.confirm_manual(staff['store_id'], checkout_id, staff['id'], body.reason)))


@router.post('/merchant/checkouts/{checkout_id}/close')
@_serialize_configuration
def close_checkout(checkout_id: str, body: CloseBody, staff=Depends(require_merchant)):
    row = checkout.begin_closure(staff['store_id'], checkout_id, staff['id'])
    external_id = row['external_order_id'] or body.externalOrderId.strip()
    if not external_id:
        return ok(_dto(checkout.record_closure_result(staff['store_id'], checkout_id, staff['id'], '', False)))
    config = _settings(staff['store_id'])
    verified = False
    if config:
        try:
            client = VmqClient(config['base_url'], config['secret'])
            remote = client.order(external_id)
            if vmq_protocol.verify_remote_identity(remote, row, external_id):
                if remote['state'] == 0:
                    client.close(external_id)
                    remote = client.order(external_id)
                terminal = (-1, 1, 2) if row['state'] == 'paid' and row['confirmation_source'] == 'manual' else (-1,)
                verified = vmq_protocol.verify_remote_identity(remote, row, external_id) and remote['state'] in terminal
        except (VmqError, ValueError, TypeError):
            verified = False
    return ok(_dto(checkout.record_closure_result(staff['store_id'], checkout_id, staff['id'], external_id, verified)))


@router.post('/merchant/checkouts/{checkout_id}/check-remote')
def check_remote(checkout_id: str, staff=Depends(require_merchant)):
    row = db.query_one('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (checkout_id, staff['store_id']))
    if not row:
        raise ApiError(E_NOT_FOUND, '结算单不存在')
    config = _settings(staff['store_id'])
    state_value = None
    if config and row['external_order_id']:
        try:
            remote = VmqClient(config['base_url'], config['secret']).order(row['external_order_id'])
            if vmq_protocol.verify_remote_identity(remote, row, row['external_order_id']):
                state_value = remote['state']
        except (VmqError, ValueError, TypeError):
            pass
    return ok(_dto(checkout.record_remote_probe(staff['store_id'], checkout_id, staff['id'], state_value)))


@router.post('/merchant/checkouts/{checkout_id}/reconcile-closed')
def reconcile_checkout(checkout_id: str, body: ReconcileBody, staff=Depends(require_merchant)):
    return ok(_dto(checkout.reconcile_closed(staff['store_id'], checkout_id, staff['id'], body.reason, body.isolated)))


@router.get('/merchant/checkouts')
def list_checkouts(staff=Depends(require_merchant)):
    rows = db.query_all('SELECT * FROM table_checkouts WHERE store_id=? ORDER BY created_at DESC LIMIT 100', (staff['store_id'],))
    return ok({'list': [_dto(row) for row in rows]})


@router.get('/merchant/vmq/incidents')
def list_incidents(staff=Depends(require_merchant)):
    rows = db.query_all('SELECT * FROM checkout_incidents WHERE store_id=? ORDER BY id DESC LIMIT 100', (staff['store_id'],))
    return ok({'list': [dict(row) for row in rows]})


@router.post('/merchant/vmq/incidents/{incident_id}/resolve')
def resolve_incident(incident_id: int, body: ConfirmBody, staff=Depends(require_merchant)):
    reason = body.reason.strip()
    if not reason:
        raise ApiError(E_PARAM, '请填写核对结果')
    with db.write() as conn:
        row = conn.execute('SELECT * FROM checkout_incidents WHERE id=? AND store_id=?', (incident_id, staff['store_id'])).fetchone()
        if not row:
            raise ApiError(E_NOT_FOUND, '异常记录不存在')
        if not row['resolved_at']:
            conn.execute('UPDATE checkout_incidents SET resolved_at=?,resolved_by=?,resolution=? WHERE id=?', (now_iso(), staff['id'], reason, incident_id))
        row = conn.execute('SELECT * FROM checkout_incidents WHERE id=?', (incident_id,)).fetchone()
    return ok(dict(row))


@router.get('/vmq/notify/{store_id}')
def notify(store_id: str, request: Request):
    config = _settings(store_id)
    if not config:
        if db.query_one('SELECT 1 FROM stores WHERE id=?', (store_id,)):
            db.execute('INSERT INTO checkout_incidents (store_id,kind,created_at) VALUES (?,?,?)', (store_id, 'callback_without_configuration', now_iso()))
        return PlainTextResponse('error')
    names = ('payId', 'param', 'type', 'price', 'reallyPrice', 'sign')
    fields = {name: request.query_params.get(name, '') if len(request.query_params.getlist(name)) == 1 else '' for name in names}
    remote_verified = False
    if vmq_protocol.verify_callback(fields, config['secret']):
        row = db.query_one('SELECT * FROM table_checkouts WHERE id=? AND store_id=?', (fields['payId'], store_id))
        if row and row['external_order_id']:
            try:
                remote = VmqClient(config['base_url'], config['secret']).order(row['external_order_id'])
                remote_verified = vmq_protocol.verify_remote_paid(remote, row)
            except (VmqError, ValueError):
                pass
    return PlainTextResponse('success' if checkout.process_callback(store_id, fields, config['secret'], remote_verified) else 'error')

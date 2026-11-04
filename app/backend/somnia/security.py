"""鉴权：商家 JWT 风格 token（HS256，纯标准库）+ 顾客桌台匿名会话。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Dict, Optional

from . import config, db
from .errors import ApiError, E_AUTH, E_SESSION_EXPIRED
from .utils import iso, utcnow


# ---------------- 密码 ----------------
def hash_password(password: str, iterations: int = 120000) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, salt, digest.hex())


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, digest = stored.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    calc = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iterations))
    return hmac.compare_digest(calc.hex(), digest)


# ---------------- 商家 token ----------------
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _sign(payload: Dict[str, Any]) -> str:
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    head = _b64e(body)
    sig = hmac.new(config.token_secret().encode("utf-8"), head.encode("ascii"), hashlib.sha256).hexdigest()
    return head + "." + sig


def issue_merchant_token(staff_row, ttl_hours: Optional[int] = None, session_id: Optional[str] = None) -> str:
    ttl = ttl_hours or config.MERCHANT_TOKEN_TTL_HOURS
    now = int(time.time())
    payload = {
        "sub": staff_row["id"],
        "username": staff_row["username"],
        "role": staff_row["role"],
        "storeId": staff_row["store_id"],
        "iat": now,
        "exp": now + ttl * 3600,
        "typ": "merchant",
    }
    if session_id:
        payload["sid"] = session_id
    return _sign(payload)


def decode_merchant_token(token: str) -> Dict[str, Any]:
    try:
        head, sig = token.split(".", 1)
    except ValueError:
        raise ApiError(E_AUTH, "登录态无效，请重新登录")
    expect = hmac.new(config.token_secret().encode("utf-8"), head.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expect):
        raise ApiError(E_AUTH, "登录态无效，请重新登录")
    try:
        payload = json.loads(_b64d(head).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ApiError(E_AUTH, "登录态无效，请重新登录")
    if payload.get("typ") != "merchant":
        raise ApiError(E_AUTH, "登录态无效，请重新登录")
    if int(payload.get("exp", 0)) <= int(time.time()):
        raise ApiError(E_AUTH, "登录已过期", {"reason": "access_expired"})
    return payload


# ---------------- 顾客桌台会话 ----------------
def create_table_session(table_row, device_info: Optional[Dict[str, Any]] = None):
    from datetime import timedelta

    now = utcnow()
    expires = now + timedelta(hours=config.TABLE_SESSION_TTL_HOURS)
    sid = "ts_" + secrets.token_hex(8)
    token = "tt_" + secrets.token_urlsafe(24)
    with db.write() as conn:
        conn.execute(
            "INSERT INTO table_sessions (id, token, store_id, table_id, device_json, created_at, expires_at, last_seen_at, revoked)"
            " VALUES (?,?,?,?,?,?,?,?,0)",
            (sid, token, table_row["store_id"], table_row["id"],
             json.dumps(device_info or {}, ensure_ascii=False), iso(now), iso(expires), iso(now)),
        )
    return db.query_one("SELECT * FROM table_sessions WHERE id=?", (sid,))


def renew_table_session(table_row, token: str):
    """持有原 token 才能延续原会话；停用或不属于此桌的凭据不可续期。"""
    from datetime import timedelta

    now = utcnow()
    with db.write() as conn:
        row = conn.execute("SELECT * FROM table_sessions WHERE token=?", (token,)).fetchone()
        if not row or row['revoked'] or row['table_id'] != table_row['id']:
            raise ApiError(E_SESSION_EXPIRED, "桌台会话已失效，请重新扫码")
        conn.execute("UPDATE table_sessions SET expires_at=?, last_seen_at=? WHERE id=?",
                     (iso(now + timedelta(hours=config.TABLE_SESSION_TTL_HOURS)), iso(now), row['id']))
    return db.query_one("SELECT * FROM table_sessions WHERE id=?", (row['id'],))


def load_table_session(token: str):
    if not token:
        raise ApiError(E_AUTH, "缺少桌台会话，请重新扫码")
    row = db.query_one("SELECT * FROM table_sessions WHERE token=?", (token,))
    if not row:
        raise ApiError(E_SESSION_EXPIRED, "桌台会话已失效，请重新扫码")
    if row["revoked"]:
        raise ApiError(E_SESSION_EXPIRED, "桌台会话已失效，请重新扫码")
    if row["expires_at"] <= iso(utcnow()):
        raise ApiError(E_SESSION_EXPIRED, "桌台会话已过期，请重新扫码")
    db.execute("UPDATE table_sessions SET last_seen_at=? WHERE id=?", (iso(utcnow()), row["id"]))
    return row


def _refresh_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_merchant_session(staff):
    now = int(time.time())
    sid = "ms_" + secrets.token_hex(16)
    refresh = secrets.token_urlsafe(48)
    absolute = now + config.MERCHANT_SESSION_ABSOLUTE_DAYS * 86400
    idle = min(absolute, now + config.MERCHANT_SESSION_IDLE_DAYS * 86400)
    with db.write() as conn:
        conn.execute("INSERT INTO merchant_sessions (id, staff_id, refresh_hash, idle_expires, absolute_expires, revoked) VALUES (?,?,?,?,?,0)", (sid, staff["id"], _refresh_hash(refresh), idle, absolute))
    return merchant_credentials(staff, sid, refresh, idle, absolute)


def merchant_credentials(staff, sid, refresh, idle, absolute):
    return {"accessToken": issue_merchant_token(staff, session_id=sid),
            "expiresIn": config.MERCHANT_TOKEN_TTL_HOURS * 3600,
            "refreshToken": refresh, "idleExpiresAt": idle, "absoluteExpiresAt": absolute}


def refresh_merchant_session(refresh, request_id):
    now = int(time.time())
    with db.write() as conn:
        session = conn.execute("SELECT * FROM merchant_sessions WHERE refresh_hash=?", (_refresh_hash(refresh),)).fetchone()
        retry = False
        if not session:
            session = conn.execute("SELECT * FROM merchant_sessions WHERE previous_hash=? AND request_id=?", (_refresh_hash(refresh), request_id)).fetchone()
            retry = bool(session)
        if not session:
            raise ApiError(E_AUTH, "续期凭据无效，请重新登录", {"reason": "refresh_invalid"})
        if session["revoked"]:
            raise ApiError(E_AUTH, "会话已撤销，请重新登录", {"reason": "session_revoked"})
        if session["idle_expires"] <= now or session["absolute_expires"] <= now:
            raise ApiError(E_AUTH, "会话已过期，请重新登录", {"reason": "session_expired"})
        staff = conn.execute("SELECT * FROM staff WHERE id=?", (session["staff_id"],)).fetchone()
        if not staff or not staff["active"]:
            raise ApiError(E_AUTH, "账号已停用", {"reason": "account_disabled"})
        new_refresh = _b64e(hmac.new(config.token_secret().encode("utf-8"), (refresh + ":" + request_id).encode("utf-8"), hashlib.sha256).digest())
        idle = session["idle_expires"] if retry else min(session["absolute_expires"], now + config.MERCHANT_SESSION_IDLE_DAYS * 86400)
        if not retry:
            conn.execute("UPDATE merchant_sessions SET refresh_hash=?, previous_hash=?, request_id=?, idle_expires=? WHERE id=?", (_refresh_hash(new_refresh), _refresh_hash(refresh), request_id, idle, session["id"]))
        return merchant_credentials(staff, session["id"], new_refresh, idle, session["absolute_expires"])


def validate_merchant_session(payload):
    sid = payload.get("sid")
    if not sid:
        return  # legacy token
    row = db.query_one("SELECT * FROM merchant_sessions WHERE id=? AND staff_id=?", (sid, payload.get("sub")))
    now = int(time.time())
    if not row:
        raise ApiError(E_AUTH, "会话已失效，请重新登录", {"reason": "session_invalid"})
    if row["revoked"]:
        raise ApiError(E_AUTH, "会话已撤销，请重新登录", {"reason": "session_revoked"})
    if row["idle_expires"] <= now or row["absolute_expires"] <= now:
        raise ApiError(E_AUTH, "会话已过期，请重新登录", {"reason": "session_expired"})


def revoke_merchant_session(refresh, request_id):
    """Allow logout during a rotation, even if the access token has expired."""
    digest = _refresh_hash(refresh)
    with db.write() as conn:
        session = conn.execute("SELECT id FROM merchant_sessions WHERE refresh_hash=?", (digest,)).fetchone()
        if not session and request_id:
            session = conn.execute("SELECT id FROM merchant_sessions WHERE previous_hash=? AND request_id=?", (digest, request_id)).fetchone()
        if not session:
            return False
        conn.execute("UPDATE merchant_sessions SET revoked=1 WHERE id=?", (session["id"],))
        return True

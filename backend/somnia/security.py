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


def issue_merchant_token(staff_row, ttl_hours: Optional[int] = None) -> str:
    ttl = ttl_hours or config.MERCHANT_TOKEN_TTL_HOURS
    payload = {
        "sub": staff_row["id"],
        "username": staff_row["username"],
        "role": staff_row["role"],
        "storeId": staff_row["store_id"],
        "iat": int(time.time()),
        "exp": int(time.time()) + ttl * 3600,
        "typ": "merchant",
    }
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
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ApiError(E_AUTH, "登录已过期，请重新登录")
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

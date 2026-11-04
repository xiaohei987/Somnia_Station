"""FastAPI 依赖：商家鉴权、店长权限、顾客桌台会话、对外基地址推断。"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, Request

from . import config, db, security
from .errors import ApiError, E_AUTH, E_FORBIDDEN


def _bearer(request: Request) -> Optional[str]:
    header = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


def client_base_url(request: Request) -> str:
    """二维码 / 图片 URL 用的对外地址：环境变量优先，其次按请求 Host 推断（手机扫码最省事）。"""
    if config.PUBLIC_BASE_URL:
        return config.PUBLIC_BASE_URL
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "http"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return "%s://%s" % (proto, host)


def require_merchant(request: Request):
    token = _bearer(request)
    if not token:
        raise ApiError(E_AUTH, "缺少登录凭据，请先登录")
    payload = security.decode_merchant_token(token)
    security.validate_merchant_session(payload)
    staff = db.query_one("SELECT * FROM staff WHERE id=?", (payload.get("sub"),))
    if not staff or not staff["active"]:
        raise ApiError(E_AUTH, "账号不存在或已停用", {"reason": "account_disabled"})
    return staff


def merchant_from_token(token: str):
    """给 <img src>、EventSource 这类无法自定义 header 的场景用。"""
    payload = security.decode_merchant_token((token or "").strip())
    security.validate_merchant_session(payload)
    staff = db.query_one("SELECT * FROM staff WHERE id=?", (payload.get("sub"),))
    if not staff or not staff["active"]:
        raise ApiError(E_AUTH, "账号不存在或已停用", {"reason": "account_disabled"})
    return staff


def require_merchant_flexible(request: Request, token: Optional[str] = None):
    value = token or _bearer(request)
    if not value:
        raise ApiError(E_AUTH, "缺少登录凭据，请先登录")
    return merchant_from_token(value)


def require_manager(staff=Depends(require_merchant)):
    if staff["role"] != "manager":
        raise ApiError(E_FORBIDDEN, "该操作需要店长权限")
    return staff


def require_table_session(request: Request):
    token = _bearer(request)
    return security.load_table_session(token)

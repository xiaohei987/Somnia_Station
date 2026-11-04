"""认证与会话：顾客桌台匿名会话、商家账号登录。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from .. import db, security
from ..deps import require_merchant
from ..errors import ApiError, E_AUTH, E_NOT_FOUND, E_PARAM, E_TABLE_DISABLED, E_TABLE_INVALID
from ..schemas import MerchantLogin, SessionCreate
from ..serializers import staff_dto, store_dto, table_dto
from ..errors import ok

router = APIRouter()


@router.post("/sessions", summary="扫码建立桌台会话")
def create_session(body: SessionCreate, request: Request):
    code = body.tableCode.strip()
    table = db.query_one("SELECT * FROM dining_tables WHERE table_code=?", (code,))
    if not table:
        raise ApiError(E_TABLE_INVALID, "桌台码无效，请重新扫描桌上的二维码")
    if not table["enabled"]:
        raise ApiError(E_TABLE_DISABLED, "该桌台已停用，请联系店员")
    store = db.query_one("SELECT * FROM stores WHERE id=?", (table["store_id"],))
    if not store:
        raise ApiError(E_NOT_FOUND, "门店不存在")

    device = body.deviceInfo or {"ua": request.headers.get("user-agent", "")[:200]}
    session = security.create_table_session(table, device)
    db.execute(
        "INSERT INTO usage_logs (store_id, table_id, event, payload, created_at) VALUES (?,?,?,?,?)",
        (store["id"], table["id"], "scan", session["id"], session["created_at"]),
    )
    return ok({
        "tableToken": session["token"],
        "expiresAt": session["expires_at"],
        "table": table_dto(table),
        "store": store_dto(store),
    })


@router.post("/auth/merchant/login", summary="商家登录")
def merchant_login(body: MerchantLogin):
    staff = db.query_one("SELECT * FROM staff WHERE username=?", (body.username,))
    if not staff or not security.verify_password(body.password, staff["password_hash"]):
        raise ApiError(E_AUTH, "账号或密码错误")
    if not staff["active"]:
        raise ApiError(E_AUTH, "账号已停用，请联系店长")
    token = security.issue_merchant_token(staff)
    return ok({
        "accessToken": token,
        "expiresIn": 12 * 3600,
        "user": staff_dto(staff),
    })


@router.get("/auth/merchant/me", summary="当前登录用户")
def merchant_me(staff=Depends(require_merchant)):
    return ok({"user": staff_dto(staff)})


@router.post("/auth/merchant/logout", summary="退出登录")
def merchant_logout(staff=Depends(require_merchant)):
    # 无状态 token：客户端丢弃即可；如需强制失效走改密/停用
    return ok({"loggedOut": True})

"""顾客端订单：下单、查看状态、加菜（新订单）、模拟支付、取消。"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from .. import db, domain
from ..deps import require_table_session
from ..errors import ApiError, E_NOT_FOUND, E_PARAM, ok
from ..schemas import OrderCreate
from ..serializers import order_dto

router = APIRouter()


def _own_order(order_id: str, session):
    order = db.query_one("SELECT * FROM orders WHERE id=?", (order_id,))
    if not order:
        raise ApiError(E_NOT_FOUND, "订单不存在")
    if order["table_session_id"] != session["id"]:
        # 同店其他桌不得越权查看（FR：顾客侧按桌台会话隔离）
        raise ApiError(E_NOT_FOUND, "订单不存在")
    return order


@router.post("/orders", summary="顾客下单")
def create_order(body: OrderCreate, session=Depends(require_table_session)):
    if not body.items:
        raise ApiError(E_PARAM, "购物车为空，请先选择菜品")
    items = [{"dishId": i.dishId, "skuId": i.skuId, "quantity": i.quantity, "note": i.note, "confirmedPrice": i.confirmedPrice} for i in body.items]
    order = domain.create_order(session, items, body.diners, body.note or "", body.clientOrderNo or "", body.diningType)
    return ok(order)


@router.get("/orders", summary="本桌当前会话的订单列表")
def list_my_orders(status: Optional[str] = Query(default=None), session=Depends(require_table_session)):
    # 2026-11-12：桌台释放或结算确认到账时订单会打上 customer_cleared_at 清空标记，
    # 顾客端订单页只返回未清除订单——清除后页面为空、不留记录（商家端记录不变）。
    sql = "SELECT * FROM orders WHERE table_session_id=? AND customer_cleared_at IS NULL"
    params = [session["id"]]
    if status:
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY created_at DESC"
    rows = db.query_all(sql, params)
    return ok({"list": [order_dto(r) for r in rows], "total": len(rows)})


@router.get("/orders/{order_id}", summary="订单详情（顾客端轮询状态）")
def get_order(order_id: str, session=Depends(require_table_session)):
    order = _own_order(order_id, session)
    return ok(order_dto(order, with_logs=True))


@router.post("/orders/{order_id}/pay", summary="模拟支付（仅 paymentMode=online 的联调用）")
def pay_order(order_id: str, session=Depends(require_table_session)):
    order = _own_order(order_id, session)
    if order["status"] != domain.STATUS_PENDING_PAY:
        raise ApiError(E_PARAM, "当前订单无需支付")
    return ok(domain.transition_order(order_id, "pay", "customer", "模拟支付成功"))


@router.post("/orders/{order_id}/cancel", summary="顾客取消（仅未接单前）")
def cancel_order(order_id: str, session=Depends(require_table_session)):
    order = _own_order(order_id, session)
    return ok(domain.transition_order(order_id, "cancel", "customer", "顾客取消"))

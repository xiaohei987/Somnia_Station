"""商家端订单：列表、详情、接单 / 拒单 / 完成、事件轮询与 SSE 推送。"""
from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from .. import db, domain, security
from ..deps import require_merchant, merchant_from_token
from ..errors import ApiError, E_NOT_FOUND, E_PARAM, ok
from ..schemas import RejectBody
from ..serializers import order_dto
from ..utils import day_range_utc, recent_days_start_utc

router = APIRouter()


@router.get("/merchant/orders", summary="订单列表（按状态筛选、时间倒序，默认近两天）")
def list_orders(
    status: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
    date: Optional[str] = Query(default=None, description="本地日期 YYYY-MM-DD，留空=仅近两天（昨天 00:00 起至今）"),
    keyword: Optional[str] = Query(default=None, description="桌号 / 订单号模糊匹配"),
    staff=Depends(require_merchant),
):
    store_id = staff["store_id"]
    domain.sweep_pending_pay(store_id)

    where = ["o.store_id=?"]
    params = [store_id]
    if status:
        if status == "pending_all":
            where.append("o.status IN (?,?)")
            params.extend([domain.STATUS_PENDING_PAY, domain.STATUS_PENDING_ACCEPT])
        elif status in domain.ALL_STATUS:
            where.append("o.status=?")
            params.append(status)
        else:
            raise ApiError(E_PARAM, "状态取值非法")
    if date:
        try:
            start, end = day_range_utc(date)
        except ValueError:
            raise ApiError(E_PARAM, "日期格式应为 YYYY-MM-DD")
        where.append("o.created_at>=? AND o.created_at<?")
        params.extend([start, end])
    else:
        # 未显式指定日期：只显示近两天（门店本地时间昨天 00:00 起至今）的订单
        where.append("o.created_at>=?")
        params.append(recent_days_start_utc())
    if keyword:
        where.append("(o.no LIKE ? OR o.table_id IN (SELECT id FROM dining_tables WHERE name LIKE ?))")
        params.extend(["%%%s%%" % keyword, "%%%s%%" % keyword])

    clause = " AND ".join(where)
    total_row = db.query_one("SELECT COUNT(*) AS c FROM orders o WHERE " + clause, params)
    total = total_row["c"] if total_row else 0
    rows = db.query_all(
        "SELECT o.* FROM orders o WHERE " + clause + " ORDER BY o.created_at DESC, o.id DESC LIMIT ? OFFSET ?",
        params + [pageSize, (page - 1) * pageSize],
    )
    return ok({"total": total, "page": page, "pageSize": pageSize,
               "list": [order_dto(r, with_items=True) for r in rows]})


@router.get("/merchant/orders/summary", summary="各状态订单数（App 页签角标，与列表同口径仅近两天）")
def orders_summary(staff=Depends(require_merchant)):
    rows = db.query_all(
        "SELECT status, COUNT(*) AS c FROM orders WHERE store_id=? AND created_at>=? GROUP BY status",
        (staff["store_id"], recent_days_start_utc()),
    )
    counts = {s: 0 for s in domain.ALL_STATUS}
    for row in rows:
        counts[row["status"]] = row["c"]
    counts["pendingTotal"] = counts.get(domain.STATUS_PENDING_PAY, 0) + counts.get(domain.STATUS_PENDING_ACCEPT, 0)
    return ok(counts)


@router.get("/merchant/orders/pending-snapshot", summary="待接单提醒对账快照")
def pending_snapshot(staff=Depends(require_merchant)):
    """一次查询取得本店近两天的完整 ID 集合，避免跨页读取期间订单位移。"""
    rows = db.query_all(
        "SELECT id FROM orders WHERE store_id=? AND status=? AND created_at>=? ORDER BY id",
        (staff["store_id"], domain.STATUS_PENDING_ACCEPT, recent_days_start_utc()),
    )
    return ok({"orderIds": [row["id"] for row in rows]})


@router.get("/merchant/orders/events", summary="新订单事件轮询（M1 主通道）")
def poll_events(since: int = Query(default=0, ge=0), first: bool = Query(default=False), staff=Depends(require_merchant)):
    store_id = staff["store_id"]
    domain.sweep_pending_pay(store_id)
    if first:
        # 首次进入：从当前游标开始，避免一次性吐出历史事件。
        # 用显式 first 参数区分「首次进入」与「游标尚为 0 的普通轮询」：
        # 后者必须真实返回 id>since 的事件，否则登录后产生的第一个事件（如 checkout.paid）会被静默跳过。
        cursor = domain.latest_cursor(store_id)
        events, cursor = domain.list_events(store_id, cursor)
        return ok({"cursor": cursor, "events": events, "firstPoll": True})
    events, cursor = domain.list_events(store_id, since)
    return ok({"cursor": cursor, "events": events, "firstPoll": False})


@router.get("/merchant/orders/{order_id}", summary="订单详情")
def get_order(order_id: str, staff=Depends(require_merchant)):
    order = db.query_one("SELECT * FROM orders WHERE id=? AND store_id=?", (order_id, staff["store_id"]))
    if not order:
        raise ApiError(E_NOT_FOUND, "订单不存在")
    return ok(order_dto(order, with_logs=True))


@router.post("/merchant/orders/{order_id}/accept", summary="接单")
def accept_order(order_id: str, staff=Depends(require_merchant)):
    return ok(domain.transition_order(order_id, "accept", staff["id"], store_id=staff["store_id"]))


@router.post("/merchant/orders/{order_id}/reject", summary="拒单")
def reject_order(order_id: str, body: RejectBody, staff=Depends(require_merchant)):
    if not body.reason.strip():
        raise ApiError(E_PARAM, "请选择拒单原因")
    return ok(domain.transition_order(order_id, "reject", staff["id"], body.reason.strip(), store_id=staff["store_id"]))


@router.post("/merchant/orders/{order_id}/complete", summary="完成出餐")
def complete_order(order_id: str, staff=Depends(require_merchant)):
    return ok(domain.transition_order(order_id, "complete", staff["id"], store_id=staff["store_id"]))


@router.post("/merchant/orders/{order_id}/confirm-payment", summary="确认收款（线下模式，待支付 → 待接单）")
def confirm_payment(order_id: str, staff=Depends(require_merchant)):
    return ok(domain.transition_order(order_id, "pay", staff["id"], "商家确认收款", store_id=staff["store_id"]))


@router.get("/merchant/stream", summary="SSE 事件推送（M2 实时通道，接口草案 §7 预留）")
async def stream(request: Request, token: Optional[str] = Query(default=None), since: int = Query(default=0, ge=0)):
    staff = merchant_from_token(token or (request.headers.get("authorization") or "")[7:])
    store_id = staff["store_id"]
    cursor = since or domain.latest_cursor(store_id)

    async def generator():
        nonlocal cursor
        idle = 0
        yield "retry: 3000\n\n"
        while True:
            if await request.is_disconnected():
                break
            events, cursor = domain.list_events(store_id, cursor)
            if events:
                idle = 0
                for event in events:
                    yield "id: %d\ndata: %s\n\n" % (event["id"], json.dumps(event, ensure_ascii=False))
            else:
                idle += 1
                if idle % 15 == 0:   # 心跳，防代理断连
                    yield ": ping\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(generator(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

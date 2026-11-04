"""领域逻辑：订单创建 / 状态机 / 事件 / 统计口径。路由层只负责解析参数与鉴权。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from . import db, specs
from .errors import (
    ApiError, E_DISH_SOLDOUT, E_NOT_FOUND, E_STATUS_CONFLICT, E_STORE_CLOSED, E_TABLE_DISABLED,
)
from .serializers import order_dto
from .utils import (
    day_range_utc, iso, is_store_open, local_date_of, local_now, now_iso, short_id, today_local_str, utcnow,
)

STATUS_PENDING_PAY = "pending_pay"
STATUS_PENDING_ACCEPT = "pending_accept"
STATUS_COOKING = "cooking"
STATUS_COMPLETED = "completed"
STATUS_CANCELLED = "cancelled"

ALL_STATUS = [STATUS_PENDING_PAY, STATUS_PENDING_ACCEPT, STATUS_COOKING, STATUS_COMPLETED, STATUS_CANCELLED]

# 动作 → (允许的前置状态集合, 目标状态)
TRANSITIONS = {
    "pay": ({STATUS_PENDING_PAY}, STATUS_PENDING_ACCEPT),
    "accept": ({STATUS_PENDING_ACCEPT}, STATUS_COOKING),
    "reject": ({STATUS_PENDING_PAY, STATUS_PENDING_ACCEPT}, STATUS_CANCELLED),
    "complete": ({STATUS_COOKING}, STATUS_COMPLETED),
    "cancel": ({STATUS_PENDING_PAY, STATUS_PENDING_ACCEPT}, STATUS_CANCELLED),
}


# ---------------- 事件（商家端轮询/推送的数据源） ----------------
def emit_event(store_id: str, event_type: str, order_id: str = "", payload: Optional[Dict[str, Any]] = None) -> int:
    with db.write() as conn:
        cur = conn.execute(
            "INSERT INTO events (store_id, type, order_id, payload_json, created_at) VALUES (?,?,?,?,?)",
            (store_id, event_type, order_id, json.dumps(payload or {}, ensure_ascii=False), now_iso()),
        )
        return cur.lastrowid


def list_events(store_id: str, since: int, limit: int = 100) -> Tuple[List[Dict[str, Any]], int]:
    rows = db.query_all(
        "SELECT * FROM events WHERE store_id=? AND id>? ORDER BY id LIMIT ?", (store_id, since, limit)
    )
    events = []
    cursor = since
    for row in rows:
        cursor = row["id"]
        try:
            payload = json.loads(row["payload_json"])
        except ValueError:
            payload = {}
        events.append({
            "id": row["id"],
            "type": row["type"],
            "orderId": row["order_id"],
            "payload": payload,
            "at": row["created_at"],
        })
    # Never skip events beyond this batch, including when new events arrive
    # between the query and the response.
    return events, cursor


def latest_cursor(store_id: str) -> int:
    row = db.query_one("SELECT COALESCE(MAX(id),0) AS m FROM events WHERE store_id=?", (store_id,))
    return row["m"] if row else 0


# ---------------- 订单号 ----------------
def _next_order_no(conn, store_id: str) -> str:
    stamp = local_now().strftime("%Y%m%d")
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE store_id=? AND no LIKE ?", (store_id, "o" + stamp + "%")
    ).fetchone()
    seq = (row["c"] if row else 0) + 1
    while True:
        candidate = "o%s%03d" % (stamp, seq)
        exists = conn.execute("SELECT 1 FROM orders WHERE no=?", (candidate,)).fetchone()
        if not exists:
            return candidate
        seq += 1


def _log(conn, order_id: str, from_status: str, to_status: str, operator: str, reason: str = "") -> None:
    conn.execute(
        "INSERT INTO order_status_logs (order_id, from_status, to_status, operator, reason, at) VALUES (?,?,?,?,?,?)",
        (order_id, from_status, to_status, operator, reason, now_iso()),
    )


# ---------------- 创建订单 ----------------
def create_order(session_row, payload_items: List[Dict[str, Any]], diners: int, note: str,
                 client_order_no: str = "", dining_type: str = "dine_in") -> Dict[str, Any]:
    store = db.query_one("SELECT * FROM stores WHERE id=?", (session_row["store_id"],))
    table = db.query_one("SELECT * FROM dining_tables WHERE id=?", (session_row["table_id"],))
    if not store or not table:
        raise ApiError(E_NOT_FOUND, "门店或桌台不存在")
    if not table["enabled"]:
        raise ApiError(E_TABLE_DISABLED, "该桌台已停用，请联系店员")

    # 幂等：同一桌台会话重复提交同一 clientOrderNo，直接返回原订单
    if client_order_no:
        existed = db.query_one(
            "SELECT * FROM orders WHERE table_session_id=? AND client_order_no=?",
            (session_row["id"], client_order_no),
        )
        if existed:
            return order_dto(existed, with_logs=True)

    if not is_store_open(store["open_time"], store["close_time"]):
        raise ApiError(E_STORE_CLOSED, "门店当前未营业（营业时间 %s-%s）" % (store["open_time"], store["close_time"]))

    if not payload_items:
        raise ApiError(4000, "购物车为空，请先选择菜品")

    # 合并同菜品、校验数量
    merged: List[Dict[str, Any]] = []
    index: Dict[Tuple[str, str], int] = {}
    for raw in payload_items:
        dish_id = str(raw.get("dishId") or "").strip()
        try:
            quantity = int(raw.get("quantity") or 0)
        except (TypeError, ValueError):
            raise ApiError(4000, "菜品数量非法")
        if not dish_id:
            raise ApiError(4000, "缺少 dishId")
        if quantity < 1 or quantity > 99:
            raise ApiError(4000, "菜品数量需在 1~99 之间")
        sku_id = str(raw.get('skuId') or '')
        key = (dish_id, sku_id)
        if key in index:
            merged[index[key]]["quantity"] += quantity
            if merged[index[key]]["quantity"] > 99:
                raise ApiError(4000, "菜品数量需在 1~99 之间")
        else:
            index[key] = len(merged)
            merged.append({"dishId": dish_id, "skuId": sku_id, "quantity": quantity, "note": str(raw.get("note") or "")[:200]})

    dishes = {}
    for item in merged:
        row = db.query_one("SELECT * FROM dishes WHERE id=? AND store_id=?", (item["dishId"], session_row["store_id"]))
        if not row:
            raise ApiError(E_NOT_FOUND, "菜品不存在或已删除")
        if row["status"] == "soldout":
            raise ApiError(E_DISH_SOLDOUT, "菜品「%s」已售罄" % row["name"])
        if row["status"] != "on":
            raise ApiError(E_DISH_SOLDOUT, "菜品「%s」已下架" % row["name"])
        dishes[item["dishId"]] = row
        groups, available = specs.for_dish(row)
        sku = next((s for s in available if s['skuId'] == item['skuId']), None)
        if (groups and sku is None) or (not groups and item['skuId']):
            raise ApiError(1005, '所选规格已调整，请重新选择', http_status=409)
        item['price'] = sku['price'] if sku else row['price_cents']
        item['specNames'] = sku['names'] if sku else []

    total = sum(i['price'] * i["quantity"] for i in merged)
    item_count = sum(i["quantity"] for i in merged)
    diners = max(1, min(int(diners or 1), 99))
    note = (note or "")[:200]
    status = STATUS_PENDING_ACCEPT if store["payment_mode"] == "offline" else STATUS_PENDING_PAY
    now = now_iso()

    with db.write() as conn:
        order_id = short_id("o", 10)
        no = _next_order_no(conn, session_row["store_id"])
        pickup_no = None
        if dining_type == "takeaway":
            seq = conn.execute(
                "SELECT COALESCE(MAX(CAST(SUBSTR(pickup_no, 3) AS INTEGER)), 0) + 1 AS n "
                "FROM orders WHERE store_id=? AND pickup_no LIKE 'P-%'", (session_row["store_id"],)
            ).fetchone()["n"]
            pickup_no = "P-%d" % seq
        conn.execute(
            "INSERT INTO orders (id, no, store_id, table_id, table_session_id, status, diners, note, total_cents,"
            " item_count, reject_reason, client_order_no, created_at, paid_at, updated_at, dining_type, pickup_no)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,'',?,?,NULL,?,?,?)",
            (order_id, no, session_row["store_id"], session_row["table_id"], session_row["id"], status,
             diners, note, total, item_count, client_order_no, now, now, dining_type, pickup_no),
        )
        for item in merged:
            dish = dishes[item["dishId"]]
            conn.execute(
                "INSERT INTO order_items (order_id, dish_id, name, price_cents, quantity, subtotal_cents, note, sku_id, specs_json)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (order_id, dish["id"], dish["name"], item['price'], item["quantity"],
                 item['price'] * item["quantity"], item["note"], item['skuId'] or None,
                 json.dumps(item['specNames'], ensure_ascii=False)),
            )
            conn.execute(
                "UPDATE dishes SET monthly_sales = monthly_sales + ? WHERE id=?",
                (item["quantity"], dish["id"]),
            )
        _log(conn, order_id, "", status, "customer")
        if dining_type == "dine_in":
            conn.execute("UPDATE dining_tables SET status='dining', updated_at=? WHERE id=?", (now, table["id"]))
        conn.execute(
            "INSERT INTO events (store_id, type, order_id, payload_json, created_at) VALUES (?,?,?,?,?)",
            (session_row["store_id"], "order.created", order_id,
             json.dumps({"orderId": order_id, "no": no, "tableName": table["name"], "status": status,
                         "total": total, "diningType": dining_type, "pickupNo": pickup_no}, ensure_ascii=False), now),
        )
        conn.execute(
            "INSERT INTO usage_logs (store_id, table_id, event, payload, created_at) VALUES (?,?,?,?,?)",
            (session_row["store_id"], table["id"], "submit_order", order_id, now),
        )

    row = db.query_one("SELECT * FROM orders WHERE id=?", (order_id,))
    return order_dto(row, with_logs=True)


# ---------------- 状态迁移 ----------------
def transition_order(order_id: str, action: str, operator: str, reason: str = "",
                     store_id: Optional[str] = None) -> Dict[str, Any]:
    order = db.query_one("SELECT * FROM orders WHERE id=?", (order_id,))
    if not order:
        raise ApiError(E_NOT_FOUND, "订单不存在")
    if store_id and order["store_id"] != store_id:
        raise ApiError(E_NOT_FOUND, "订单不存在")

    allowed, target = TRANSITIONS[action]
    if order["status"] not in allowed:
        raise ApiError(E_STATUS_CONFLICT,
                       "当前订单状态（%s）不支持该操作" % order["status"])

    now = now_iso()
    with db.write() as conn:
        sets = {"status": target, "updated_at": now}
        if action == "accept":
            sets["accepted_at"] = now
            sets["accepted_by"] = operator
            sets["paid_at"] = order["paid_at"] or now   # 线下收款：接单即视为确认收款（M-Q3 口径）
        elif action == "pay":
            sets["paid_at"] = now
        elif action in ("reject", "cancel"):
            sets["cancelled_at"] = now
            sets["reject_reason"] = reason if action == "reject" else (reason or "顾客取消")
        elif action == "complete":
            sets["completed_at"] = now
        assignments = ", ".join("%s=?" % k for k in sets)
        conn.execute("UPDATE orders SET %s WHERE id=?" % assignments, tuple(sets.values()) + (order_id,))
        _log(conn, order_id, order["status"], target, operator, reason)
        table = conn.execute("SELECT * FROM dining_tables WHERE id=?", (order["table_id"],)).fetchone()
        payload = {"orderId": order_id, "no": order["no"], "from": order["status"], "to": target,
                   "tableName": table["name"] if table else "", "reason": reason}
        conn.execute(
            "INSERT INTO events (store_id, type, order_id, payload_json, created_at) VALUES (?,?,?,?,?)",
            (order["store_id"], "order.status", order_id, json.dumps(payload, ensure_ascii=False), now),
        )
        # 桌台释放不在此处自动发生：按 PRD §4 流程，需「结账离店」后由商家点「释放桌台」
        # （顾客可能加菜，出餐完成 ≠ 离店）。

    row = db.query_one("SELECT * FROM orders WHERE id=?", (order_id,))
    return order_dto(row, with_logs=True)


def sweep_pending_pay(store_id: str, minutes: int = 15) -> int:
    """待支付超时自动取消（PRD §4 状态机「超时未支付 → 已取消」）。"""
    from datetime import timedelta

    deadline = iso(utcnow() - timedelta(minutes=minutes))
    rows = db.query_all(
        "SELECT id FROM orders WHERE store_id=? AND status='pending_pay' AND created_at < ?", (store_id, deadline)
    )
    for row in rows:
        try:
            transition_order(row["id"], "cancel", "system", "超时未支付")
        except ApiError:
            pass
    return len(rows)


# ---------------- 统计 ----------------
def stats_summary(store_id: str, day: Optional[str] = None) -> Dict[str, Any]:
    day = day or today_local_str()
    start, end = day_range_utc(day)
    rows = db.query_all(
        "SELECT status, total_cents, paid_at, created_at FROM orders WHERE store_id=? AND created_at>=? AND created_at<?",
        (store_id, start, end),
    )
    revenue = 0
    paid_orders = 0
    completed = 0
    cancelled = 0
    for row in rows:
        if row["status"] == STATUS_CANCELLED:
            cancelled += 1
            continue
        if row["status"] == STATUS_COMPLETED:
            completed += 1
        if row["paid_at"]:
            revenue += row["total_cents"]
            paid_orders += 1
    return {
        "date": day,
        "revenue": revenue,
        "orderCount": len(rows),
        "paidOrderCount": paid_orders,
        "completedCount": completed,
        "cancelledCount": cancelled,
        "avgTicket": int(round(revenue / paid_orders)) if paid_orders else 0,
        "caliber": "营收 = 已确认收款（线下模式接单即视为收款）且未取消的订单金额之和",
    }


def stats_top_dishes(store_id: str, range_key: str = "today", limit: int = 10) -> Dict[str, Any]:
    if range_key in ("7d", "week"):
        days = 7
    elif range_key in ("30d", "month"):
        days = 30
    else:
        days = 1
    if days == 1:
        start, end = day_range_utc(today_local_str())
    else:
        from datetime import timedelta

        end_day = local_now().strftime("%Y-%m-%d")
        start_day = (local_now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        start, _ = day_range_utc(start_day)
        _, end = day_range_utc(end_day)
    rows = db.query_all(
        "SELECT i.dish_id AS dishId, i.name AS name, SUM(i.quantity) AS qty, SUM(i.subtotal_cents) AS amount"
        " FROM order_items i JOIN orders o ON o.id = i.order_id"
        " WHERE o.store_id=? AND o.status!='cancelled' AND o.created_at>=? AND o.created_at<?"
        " GROUP BY i.dish_id, i.name ORDER BY qty DESC LIMIT ?",
        (store_id, start, end, limit),
    )
    return {"range": range_key, "list": [
        {"dishId": r["dishId"], "name": r["name"], "quantity": r["qty"], "amount": r["amount"]} for r in rows
    ]}


def stats_revenue(store_id: str, date_from: str, date_to: str) -> Dict[str, Any]:
    start, _ = day_range_utc(date_from)
    _, end = day_range_utc(date_to)
    rows = db.query_all(
        "SELECT created_at, status, total_cents, paid_at FROM orders WHERE store_id=? AND created_at>=? AND created_at<?",
        (store_id, start, end),
    )
    buckets: Dict[str, Dict[str, int]] = {}
    for row in rows:
        day = local_date_of(row["created_at"])
        bucket = buckets.setdefault(day, {"revenue": 0, "orderCount": 0, "cancelledCount": 0})
        bucket["orderCount"] += 1
        if row["status"] == STATUS_CANCELLED:
            bucket["cancelledCount"] += 1
            continue
        if row["paid_at"]:
            bucket["revenue"] += row["total_cents"]
    series = [{"date": d, **buckets[d]} for d in sorted(buckets)]
    return {
        "from": date_from,
        "to": date_to,
        "series": series,
        "totalRevenue": sum(b["revenue"] for b in buckets.values()),
        "totalOrders": sum(b["orderCount"] for b in buckets.values()),
    }

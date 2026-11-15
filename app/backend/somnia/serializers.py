"""序列化：数据库行 → 接口 DTO。字段名与《接口草案》保持一致（camelCase）。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import db, specs


def cents(value: Optional[int]) -> int:
    return int(value or 0)


def store_dto(row, with_all: bool = False) -> Dict[str, Any]:
    if not row:
        return {}
    data = {
        "id": row["id"],
        "name": row["name"],
        "announcement": row["announcement"],
        "themeColor": row["theme_color"],
        "defaultDiners": row["default_diners"],
        "paymentMode": row["payment_mode"],
        "open": bool(row["is_open"]),
    }
    if with_all:
        data.update({
            "openTime": row["open_time"],
            "closeTime": row["close_time"],
            "phone": row["phone"],
            "address": row["address"],
            "updatedAt": row["updated_at"],
        })
    return data


def table_dto(row, with_code: bool = True) -> Dict[str, Any]:
    data = {
        "id": row["id"],
        "name": row["name"],
        "status": row["status"],
        "seats": row["seats"],
        "currentDiners": row["current_diners"] if row["status"] == "dining" else None,
        "enabled": bool(row["enabled"]),
        "sort": row["sort"],
    }
    if with_code:
        data["tableCode"] = row["table_code"]
    # 该桌未结（未收款）堂食订单数（列表页角标用）：按收款状态计数，与结算预览口径一致——
    # 已收款订单自动移出计数，已结清待释放的桌台不会被误读为仍有未结订单。
    open_orders = db.query_one(
        "SELECT COUNT(*) AS c FROM orders WHERE table_id=? AND dining_type='dine_in' AND paid_at IS NULL AND status!='cancelled'",
        (row["id"],),
    )
    data["openOrderCount"] = open_orders["c"] if open_orders else 0
    # F-M014：是否有活跃桌台会话（未撤销），桌台页「结算」按钮的可用性依据之一。
    active_session = db.query_one(
        "SELECT 1 FROM table_sessions WHERE table_id=? AND store_id=? AND revoked=0 LIMIT 1",
        (row["id"], row["store_id"]),
    )
    data["hasActiveSession"] = bool(active_session)
    return data


def dish_dto(row, with_admin: bool = False) -> Dict[str, Any]:
    data = {
        "id": row["id"],
        "name": row["name"],
        "price": cents(row["price_cents"]),
        "image": row["image"],
        "description": row["description"],
        "monthlySales": row["monthly_sales"],
        "status": row["status"],
        "categoryId": row["category_id"],
        "soldOut": row["status"] == "soldout",
    }
    groups, skus = specs.for_dish(row)
    if groups:
        data['specs'] = groups
        data['skus'] = [{k: v for k, v in sku.items() if k != 'names'} for sku in skus]
    if with_admin:
        data.update({
            "categoryId": row["category_id"],
            "sort": row["sort"],
            "updatedAt": row["updated_at"],
        })
    return data


def category_dto(row, dishes: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    data = {"id": row["id"], "name": row["name"], "sort": row["sort"], "enabled": bool(row["enabled"])}
    if dishes is not None:
        data["dishes"] = dishes
    return data


def order_item_dto(row) -> Dict[str, Any]:
    import json
    data = {
        "dishId": row["dish_id"],
        "name": row["name"],
        "price": row["price_cents"],
        "quantity": row["quantity"],
        "subtotal": row["subtotal_cents"],
        "note": row["note"],
    }
    if row['sku_id']:
        data['skuId'] = row['sku_id']
        data['specs'] = json.loads(row['specs_json'])
    return data


def order_dto(order_row, with_items: bool = True, with_logs: bool = False) -> Dict[str, Any]:
    table = db.query_one("SELECT * FROM dining_tables WHERE id=?", (order_row["table_id"],))
    data = {
        "orderId": order_row["id"],
        "no": order_row["no"],
        "status": order_row["status"],
        "diningType": order_row["dining_type"],
        "tableId": order_row["table_id"],
        "tableSessionId": order_row["table_session_id"],
        "diners": order_row["diners"],
        "note": order_row["note"],
        "amount": {"total": order_row["total_cents"], "itemCount": order_row["item_count"]},
        "rejectReason": order_row["reject_reason"],
        "createdAt": order_row["created_at"],
        "paidAt": order_row["paid_at"],
        "acceptedAt": order_row["accepted_at"],
        "completedAt": order_row["completed_at"],
        "cancelledAt": order_row["cancelled_at"],
        "updatedAt": order_row["updated_at"],
    }
    if order_row["dining_type"] == "takeaway":
        data["pickupNo"] = order_row["pickup_no"]
    else:
        # 桌台行存在用实时桌名；桌台已被物理删除时回退下单时的桌名快照
        data["table"] = (
            {"id": table["id"], "name": table["name"]} if table
            else ({"id": order_row["table_id"], "name": order_row["table_name"]} if order_row["table_name"] else None)
        )
    if with_items:
        items = db.query_all("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (order_row["id"],))
        data["items"] = [order_item_dto(i) for i in items]
    if with_logs:
        logs = db.query_all("SELECT * FROM order_status_logs WHERE order_id=? ORDER BY id", (order_row["id"],))
        data["timeline"] = [
            {"from": l["from_status"], "to": l["to_status"], "operator": l["operator"], "reason": l["reason"], "at": l["at"]}
            for l in logs
        ]
    return data


def service_call_dto(row) -> Dict[str, Any]:
    table = db.query_one("SELECT * FROM dining_tables WHERE id=?", (row["table_id"],))
    store = db.query_one("SELECT payment_mode FROM stores WHERE id=?", (row['store_id'],))
    # backend-0003：未收款判定按桌台聚合，不限定呼叫所属会话。
    pending_vmq = db.query_one("SELECT 1 FROM orders WHERE store_id=? AND table_id=? AND payment_origin='vmq' AND paid_at IS NULL AND status!='cancelled' LIMIT 1", (row['store_id'], row['table_id'])) if row['kind'] == 'bill' else None
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row["status"],
        "table": (
            {"id": table["id"], "name": table["name"]} if table
            else ({"id": row["table_id"], "name": row["table_name"]} if row["table_name"] else None)
        ),
        "note": row["note"],
        "createdAt": row["created_at"],
        "resolvedAt": row["resolved_at"],
        "checkoutRequired": row['kind'] == 'bill' and bool(row['checkout_required'] or (store and store['payment_mode'] == 'vmq') or pending_vmq),
    }


def staff_dto(row) -> Dict[str, Any]:
    from .seed import TEST_STORE_ID
    store = db.query_one("SELECT * FROM stores WHERE id=?", (row["store_id"],))
    return {
        "id": row["id"],
        "username": row["username"],
        "displayName": row["display_name"],
        # 历史遗留字段：统一商家账号恒为 'manager'（ADR-0003），仅为兼容旧缓存页面保留，新代码不得依赖
        "role": row["role"],
        "isTester": row["store_id"] == TEST_STORE_ID,
        "store": {"id": store["id"], "name": store["name"]} if store else None,
    }


def menu_dto(store_row, categories_with_dishes: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"store": store_dto(store_row), "categories": categories_with_dishes}

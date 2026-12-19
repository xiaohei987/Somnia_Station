"""Tools operating exclusively on the isolated test store."""
from __future__ import annotations

import json
from datetime import timedelta
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import db
from ..deps import require_merchant
from ..errors import ApiError, E_FORBIDDEN, E_NOT_FOUND, E_PARAM, E_STATUS_CONFLICT, ok
from ..seed import TEST_STORE_ID
from ..utils import iso, now_iso, short_id, utcnow

router = APIRouter()

# 生成数量与金额的上限保持单次请求轻量，避免测试工具一次性写入大表。
COUNT_MAX = 20
ITEM_QUANTITY_MAX = 99
NAME_MAX = 60
NOTE_MAX = 200
PRICE_MAX = 10_000_000
ORDER_STATUSES = ('pending_accept', 'cooking', 'completed', 'cancelled')
STATUS_LABELS = {'pending_accept': '待接单', 'cooking': '制作中', 'completed': '已完成', 'cancelled': '已取消'}
CALL_KIND_LABELS = {'service': '呼叫服务', 'bill': '需要账单', 'water': '需要加水'}


def require_tester(staff=Depends(require_merchant)):
    if staff['store_id'] != TEST_STORE_ID:
        raise ApiError(E_FORBIDDEN, '仅测试员可使用测试工具')
    return staff


class OrderItemParam(BaseModel):
    dishId: str = Field(min_length=1, max_length=64)
    quantity: int = Field(default=1, ge=1, le=ITEM_QUANTITY_MAX)
    priceCents: Optional[int] = Field(default=None, ge=0, le=PRICE_MAX)


class OrderStatusParam(BaseModel):
    status: Literal['pending_accept', 'cooking', 'completed', 'cancelled']
    count: int = Field(default=1, ge=1, le=COUNT_MAX)


class TestToolParams(BaseModel):
    # examples：示例菜品与桌台的生成参数
    dishName: Optional[str] = Field(default=None, min_length=1, max_length=NAME_MAX)
    dishPriceCents: Optional[int] = Field(default=None, ge=0, le=PRICE_MAX)
    dishCategory: Optional[str] = Field(default=None, min_length=1, max_length=NAME_MAX)
    dishOnSale: Optional[bool] = None
    dishCount: Optional[int] = Field(default=None, ge=1, le=COUNT_MAX)
    # orders：测试订单的生成参数
    tableName: Optional[str] = Field(default=None, min_length=1, max_length=NAME_MAX)
    tableSeats: Optional[int] = Field(default=None, ge=1, le=50)
    tableCount: Optional[int] = Field(default=None, ge=1, le=COUNT_MAX)
    tableId: Optional[str] = Field(default=None, min_length=1, max_length=64)
    items: Optional[List[OrderItemParam]] = Field(default=None, max_length=COUNT_MAX)
    statuses: Optional[List[OrderStatusParam]] = Field(default=None, max_length=len(ORDER_STATUSES))
    note: Optional[str] = Field(default=None, min_length=1, max_length=NOTE_MAX)
    # call：服务呼叫的生成参数
    kind: Optional[Literal['service', 'bill', 'water']] = None
    callCount: Optional[int] = Field(default=None, ge=1, le=COUNT_MAX)


class Operation(BaseModel):
    requestId: str = Field(min_length=8, max_length=100, pattern=r'^[a-zA-Z0-9_-]+$')
    action: Literal['examples', 'orders', 'call', 'reset']
    params: Optional[TestToolParams] = None


def clean_name(value, fallback):
    name = (value or '').strip()
    return name or fallback


def resolve_category(conn, name):
    """按名称复用测试门店现有分类，不存在时新建；缺省沿用「测试分类」。"""
    if name != '测试分类':
        row = conn.execute('SELECT id FROM categories WHERE store_id=? AND name=?', (TEST_STORE_ID, name)).fetchone()
        if row:
            return row['id']
    category_id = short_id('tc', 12)
    now = now_iso()
    conn.execute('INSERT INTO categories (id,store_id,name,sort,enabled,created_at,updated_at) VALUES (?,?,?,0,1,?,?)',
                 (category_id, TEST_STORE_ID, name, now, now))
    return category_id


def examples(conn, now, params=None):
    p = params or TestToolParams()
    dish_count = p.dishCount or 1
    table_count = p.tableCount or 1
    dish_name = clean_name(p.dishName, '测试菜品')
    dish_price = 1200 if p.dishPriceCents is None else p.dishPriceCents
    dish_status = 'off' if p.dishOnSale is False else 'on'
    table_name = clean_name(p.tableName, '')
    seats = p.tableSeats or 4
    category_id = resolve_category(conn, clean_name(p.dishCategory, '测试分类'))
    dish_names = []
    for index in range(dish_count):
        name = dish_name if dish_count == 1 else '%s %d' % (dish_name, index + 1)
        dish_id = short_id('td', 12)
        conn.execute('INSERT INTO dishes (id,store_id,category_id,name,price_cents,description,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',
                     (dish_id, TEST_STORE_ID, category_id, name, dish_price, '测试数据', dish_status, now, now))
        dish_names.append(name)
    table_names = []
    for index in range(table_count):
        table_id = short_id('tb', 12)
        if table_name:
            name = table_name if table_count == 1 else '%s %d' % (table_name, index + 1)
        else:
            name = '测试桌 ' + table_id[-4:]
        conn.execute("INSERT INTO dining_tables (id,store_id,name,table_code,seats,status,enabled,created_at,updated_at) VALUES (?,?,?,?,?,'free',1,?,?)",
                     (table_id, TEST_STORE_ID, name, short_id('test', 16), seats, now, now))
        table_names.append(name)
    detailed = bool(p.dishName or p.dishPriceCents is not None or p.dishCategory or p.dishOnSale is not None or p.dishCount
                    or p.tableName or p.tableSeats is not None or p.tableCount)
    if not detailed:
        return {'message': '已生成测试分类、菜品和桌台', 'dishCount': dish_count, 'tableCount': table_count}
    parts = []
    if p.dishName or p.dishPriceCents is not None or p.dishCategory or p.dishOnSale is not None or p.dishCount:
        parts.append('%d 道测试菜品「%s」（%s 分，%s）' % (dish_count, '、'.join(dish_names), dish_price, '在售' if dish_status == 'on' else '下架'))
    if p.tableName or p.tableSeats is not None or p.tableCount:
        parts.append('%d 张测试桌台「%s」（%s 座）' % (table_count, '、'.join(table_names), seats))
    return {'message': '已生成 ' + '、'.join(parts), 'dishCount': dish_count, 'tableCount': table_count}


def session(conn, table_id, now):
    session_id = short_id('ts', 16)
    conn.execute('INSERT INTO table_sessions (id,token,store_id,table_id,created_at,expires_at,last_seen_at) VALUES (?,?,?,?,?,?,?)',
                 (session_id, short_id('token', 24), TEST_STORE_ID, table_id, now, iso(utcnow() + timedelta(days=1)), now))
    return session_id


def resolve_order_plan(conn, params):
    """归一化订单参数：缺省时与一键生成完全一致（第一张可用桌、第一道在售菜品、四状态各 1 笔）。"""
    p = params or TestToolParams()
    if p.tableId:
        table = conn.execute('SELECT id,name FROM dining_tables WHERE store_id=? AND id=?', (TEST_STORE_ID, p.tableId)).fetchone()
        if not table:
            raise ApiError(E_NOT_FOUND, '所选桌台不存在于测试门店')
    else:
        table = conn.execute('SELECT id,name FROM dining_tables WHERE store_id=? AND enabled=1 ORDER BY created_at LIMIT 1', (TEST_STORE_ID,)).fetchone()
    if p.items:
        resolved_items = []
        seen_dish_ids = set()
        for item in p.items:
            if item.dishId in seen_dish_ids:
                raise ApiError(E_PARAM, '同一菜品重复选择，请合并数量')
            seen_dish_ids.add(item.dishId)
            dish = conn.execute('SELECT id,name,price_cents FROM dishes WHERE store_id=? AND id=?', (TEST_STORE_ID, item.dishId)).fetchone()
            if not dish:
                raise ApiError(E_NOT_FOUND, '所选菜品不存在于测试门店')
            resolved_items.append({'dish': dish,
                                   'quantity': item.quantity,
                                   'price_cents': dish['price_cents'] if item.priceCents is None else item.priceCents})
    else:
        dish = conn.execute("SELECT id,name,price_cents FROM dishes WHERE store_id=? AND status='on' LIMIT 1", (TEST_STORE_ID,)).fetchone()
        if not table or not dish:
            raise ApiError(E_STATUS_CONFLICT, '请先生成示例菜品和桌台')
        resolved_items = [{'dish': dish, 'quantity': 1, 'price_cents': dish['price_cents']}]
    if not table:
        raise ApiError(E_STATUS_CONFLICT, '请先生成示例菜品和桌台')
    if p.statuses:
        status_counts = {}
        for entry in p.statuses:
            if entry.status in status_counts:
                raise ApiError(E_PARAM, '同一订单状态重复勾选，请合并笔数')
            status_counts[entry.status] = entry.count
    else:
        status_counts = {status: 1 for status in ORDER_STATUSES}
    return {
        'table': table,
        'items': resolved_items,
        'status_counts': status_counts,
        'note': clean_name(p.note, '测试订单'),
    }


def orders(conn, now, params=None):
    plan = resolve_order_plan(conn, params)
    table = plan['table']
    items = plan['items']
    item_count = sum(item['quantity'] for item in items)
    total_cents = sum(item['quantity'] * item['price_cents'] for item in items)
    session_id = session(conn, table['id'], now)
    created = 0
    for status in ORDER_STATUSES:
        for _ in range(plan['status_counts'].get(status, 0)):
            order_id = short_id('or', 16)
            conn.execute('INSERT INTO orders (id,no,store_id,table_id,table_session_id,status,note,total_cents,item_count,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                         (order_id, short_id('T', 16), TEST_STORE_ID, table['id'], session_id, status, plan['note'], total_cents, item_count, now, now))
            for item in items:
                conn.execute('INSERT INTO order_items (order_id,dish_id,name,price_cents,quantity,subtotal_cents) VALUES (?,?,?,?,?,?)',
                             (order_id, item['dish']['id'], item['dish']['name'], item['price_cents'], item['quantity'], item['quantity'] * item['price_cents']))
            conn.execute("INSERT INTO events (store_id,type,order_id,payload_json,created_at) VALUES (?,'order.created',?,'{}',?)", (TEST_STORE_ID, order_id, now))
            created += 1
    db.sync_table_occupancy(conn, TEST_STORE_ID, table['id'])
    summary = '、'.join('%s %d' % (STATUS_LABELS[status], plan['status_counts'][status])
                        for status in ORDER_STATUSES if plan['status_counts'].get(status))
    detailed = bool(params and (params.tableId or params.items or params.statuses or params.note))
    if not detailed:
        return {'message': '已生成待接单、制作中、已完成和已取消测试订单', 'orderCount': created}
    return {'message': '已生成 %d 笔测试订单（%s）' % (created, summary), 'orderCount': created}


def call(conn, now, params=None):
    p = params or TestToolParams()
    table = conn.execute('SELECT id,name FROM dining_tables WHERE store_id=? AND enabled=1 ORDER BY created_at LIMIT 1', (TEST_STORE_ID,)).fetchone()
    dish = conn.execute("SELECT id FROM dishes WHERE store_id=? AND status='on' LIMIT 1", (TEST_STORE_ID,)).fetchone()
    if not table or not dish:
        raise ApiError(E_STATUS_CONFLICT, '请先生成示例菜品和桌台')
    kind = p.kind or 'service'
    note = clean_name(p.note, '测试呼叫')
    count = p.callCount or 1
    session_id = session(conn, table['id'], now)
    for _ in range(count):
        call_id = short_id('sc', 12)
        conn.execute("INSERT INTO service_calls (id,store_id,table_id,session_id,kind,status,note,created_at) VALUES (?,?,?,?,?,'pending',?,?)",
                     (call_id, TEST_STORE_ID, table['id'], session_id, kind, note, now))
        conn.execute("INSERT INTO events (store_id,type,payload_json,created_at) VALUES (?,'service_call.created',?,?)",
                     (TEST_STORE_ID, json.dumps({'callId': call_id, 'tableId': table['id']}), now))
    if not p.kind and not p.note and not p.callCount:
        return {'message': '已生成待处理测试呼叫', 'callCount': count}
    if kind == 'service':
        return {'message': '已生成 %d 条待处理测试呼叫' % count, 'callCount': count}
    return {'message': '已生成 %d 条「%s」待处理测试呼叫' % (count, CALL_KIND_LABELS[kind]), 'callCount': count}


def reset(conn, now):
    # Child tables do not carry store_id, so restrict them through their parent.
    conn.execute('DELETE FROM order_items WHERE order_id IN (SELECT id FROM orders WHERE store_id=?)', (TEST_STORE_ID,))
    conn.execute('DELETE FROM order_status_logs WHERE order_id IN (SELECT id FROM orders WHERE store_id=?)', (TEST_STORE_ID,))
    conn.execute('DELETE FROM checkout_audit WHERE checkout_id IN (SELECT id FROM table_checkouts WHERE store_id=?)', (TEST_STORE_ID,))
    conn.execute('DELETE FROM checkout_orders WHERE checkout_id IN (SELECT id FROM table_checkouts WHERE store_id=?)', (TEST_STORE_ID,))
    conn.execute('DELETE FROM table_checkouts WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM checkout_incidents WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM service_calls WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM orders WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM table_sessions WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM events WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM usage_logs WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM dishes WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM categories WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute('DELETE FROM dining_tables WHERE store_id=?', (TEST_STORE_ID,))
    conn.execute("UPDATE stores SET name='测试门店', announcement='测试环境，请勿用于真实经营', payment_mode='offline', is_open=1, updated_at=? WHERE id=?", (now, TEST_STORE_ID))
    examples(conn, now)


@router.get('/merchant/test-tools/operations/{request_id}')
def operation_status(request_id: str, staff=Depends(require_tester)):
    row = db.query_one('SELECT action,result_json FROM tester_operations WHERE request_id=?', (request_id,))
    if not row:
        raise ApiError(E_NOT_FOUND, '未找到该操作；可使用同一请求编号重试')
    return ok({'action': row['action'], 'result': json.loads(row['result_json'])})


@router.post('/merchant/test-tools/operations')
def run_operation(body: Operation, staff=Depends(require_tester)):
    now = now_iso()
    with db.write() as conn:
        previous = conn.execute('SELECT action,result_json FROM tester_operations WHERE request_id=?', (body.requestId,)).fetchone()
        if previous:
            if previous['action'] != body.action:
                raise ApiError(E_STATUS_CONFLICT, '请求编号已用于其他操作')
            # 重放忽略本次参数，始终返回历史结果。
            return ok(json.loads(previous['result_json']))
        if body.action == 'reset':
            reset(conn, now)
            result = {'message': '测试数据已重置，已恢复示例菜品和桌台'}
        elif body.action == 'examples':
            result = examples(conn, now, body.params)
        elif body.action == 'orders':
            result = orders(conn, now, body.params)
        else:
            result = call(conn, now, body.params)
        conn.execute('INSERT INTO tester_operations (request_id,action,result_json,created_at) VALUES (?,?,?,?)',
                     (body.requestId, body.action, json.dumps(result, ensure_ascii=False), now))
    return ok(result)

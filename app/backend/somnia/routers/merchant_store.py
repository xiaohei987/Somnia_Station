"""商家端门店设置、桌台管理与桌台二维码。"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from .. import db, domain, qr
from ..deps import client_base_url, require_merchant, require_merchant_flexible
from ..errors import ApiError, E_NOT_FOUND, E_PARAM, E_STATUS_CONFLICT, E_TABLE_DUP, ok
from ..schemas import StoreUpdate, TableCreate, TableUpdate
from ..serializers import category_dto, store_dto, table_dto
from ..utils import now_iso, short_id

router = APIRouter()


# ---------------- 门店 ----------------
@router.get("/merchant/store", summary="门店信息")
def get_store(staff=Depends(require_merchant)):
    store = db.query_one("SELECT * FROM stores WHERE id=?", (staff["store_id"],))
    if not store:
        raise ApiError(E_NOT_FOUND, "门店不存在")
    return ok(store_dto(store, with_all=True))


@router.put("/merchant/store", summary="修改门店信息")
def update_store(body: StoreUpdate, staff=Depends(require_merchant)):
    store = db.query_one("SELECT * FROM stores WHERE id=?", (staff["store_id"],))
    if not store:
        raise ApiError(E_NOT_FOUND, "门店不存在")
    if body.paymentMode is not None and body.paymentMode != store['payment_mode']:
        raise ApiError(E_PARAM, '支付方式由系统维护')
    if body.paymentMode == 'vmq' and store['payment_mode'] != 'vmq':
        raise ApiError(E_PARAM, '请在 Vmq 设置中完成收款码同步后启用桌台结算')
    mapping = {
        "name": "name", "announcement": "announcement", "open": "is_open", "openTime": "open_time", "closeTime": "close_time",
        "themeColor": "theme_color", "defaultDiners": "default_diners", "paymentMode": "payment_mode",
        "phone": "phone", "address": "address",
    }
    sets = {}
    for field, column in mapping.items():
        value = getattr(body, field, None)
        if field == 'paymentMode' and value == 'vmq':
            continue  # enabling is only performed by the verified Vmq endpoint
        if value is not None:
            sets[column] = value
    if not sets:
        raise ApiError(E_PARAM, "没有需要更新的字段")
    sets["updated_at"] = now_iso()
    assignments = ", ".join("%s=?" % k for k in sets)
    db.execute("UPDATE stores SET %s WHERE id=?" % assignments, tuple(sets.values()) + (staff["store_id"],))
    return ok(store_dto(db.query_one("SELECT * FROM stores WHERE id=?", (staff["store_id"],)), with_all=True))


# ---------------- 桌台 ----------------
def _pick_base(request: Request, base: Optional[str]) -> str:
    """二维码里写哪个地址：优先显式传入（线上/局域网 IP 由前端选），否则按请求 Host 推断。"""
    value = (base or "").strip()
    if value:
        if not value.startswith(("http://", "https://")):
            raise ApiError(E_PARAM, "地址前缀需以 http:// 或 https:// 开头")
        return value.rstrip("/")
    return client_base_url(request)


def _dining_url(request: Request, table_code: str, base: Optional[str] = None) -> str:
    return "%s/t/%s" % (_pick_base(request, base), table_code)


@router.get("/merchant/tables", summary="桌台列表（含空闲/就餐中与未完结订单数）")
def list_tables(status: Optional[str] = Query(default=None), staff=Depends(require_merchant)):
    sql = "SELECT * FROM dining_tables WHERE store_id=?"
    params = [staff["store_id"]]
    if status in ("free", "dining"):
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY sort, created_at"
    rows = db.query_all(sql, params)
    return ok({"list": [table_dto(r) for r in rows], "total": len(rows)})


@router.post("/merchant/tables", summary="新增桌台")
def create_table(body: TableCreate, request: Request, staff=Depends(require_merchant)):
    name = body.name.strip()
    exists = db.query_one("SELECT 1 FROM dining_tables WHERE store_id=? AND name=?", (staff["store_id"], name))
    if exists:
        raise ApiError(E_TABLE_DUP, "桌号「%s」已存在" % name)
    code = (body.tableCode or "").strip() or short_id("t-", 8)
    if db.query_one("SELECT 1 FROM dining_tables WHERE table_code=?", (code,)):
        raise ApiError(E_TABLE_DUP, "桌台码已被占用，请更换")
    now = now_iso()
    table_id = short_id("tb", 8)
    sort = body.sort if body.sort is not None else (
        (db.query_one("SELECT COALESCE(MAX(sort),0) AS m FROM dining_tables WHERE store_id=?", (staff["store_id"],))["m"] or 0) + 1
    )
    db.execute(
        "INSERT INTO dining_tables (id, store_id, name, table_code, seats, status, enabled, sort, created_at, updated_at)"
        " VALUES (?,?,?,?,?,'free',1,?,?,?)",
        (table_id, staff["store_id"], name, code, body.seats or 4, sort, now, now),
    )
    row = db.query_one("SELECT * FROM dining_tables WHERE id=?", (table_id,))
    data = table_dto(row)
    data["diningUrl"] = _dining_url(request, row["table_code"])
    return ok(data)


@router.put("/merchant/tables/{table_id}", summary="编辑桌台")
def update_table(table_id: str, body: TableUpdate, staff=Depends(require_merchant)):
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (table_id, staff["store_id"]))
    if not table:
        raise ApiError(E_NOT_FOUND, "桌台不存在")
    sets = {}
    if body.name is not None:
        dup = db.query_one(
            "SELECT 1 FROM dining_tables WHERE store_id=? AND name=? AND id<>?", (staff["store_id"], body.name.strip(), table_id)
        )
        if dup:
            raise ApiError(E_TABLE_DUP, "桌号「%s」已存在" % body.name.strip())
        sets["name"] = body.name.strip()
    if body.seats is not None:
        sets["seats"] = body.seats
    if body.sort is not None:
        sets["sort"] = body.sort
    if body.enabled is not None:
        sets["enabled"] = 1 if body.enabled else 0
        if not body.enabled:
            sets["status"] = "free"
            sets["current_diners"] = None
    if body.status is not None:
        sets["status"] = body.status
        if body.status == "free":
            sets["current_diners"] = None
    if not sets:
        raise ApiError(E_PARAM, "没有需要更新的字段")
    sets["updated_at"] = now_iso()
    assignments = ", ".join("%s=?" % k for k in sets)
    with db.write() as conn:
        conn.execute("UPDATE dining_tables SET %s WHERE id=?" % assignments, tuple(sets.values()) + (table_id,))
        if body.enabled or body.status is not None:
            db.sync_table_occupancy(conn, staff["store_id"], table_id)
    return ok(table_dto(db.query_one("SELECT * FROM dining_tables WHERE id=?", (table_id,))))


@router.delete("/merchant/tables/{table_id}", summary="删除桌台（物理删除，历史记录保留桌名快照）")
def delete_table(table_id: str, staff=Depends(require_merchant)):
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (table_id, staff["store_id"]))
    if not table:
        raise ApiError(E_NOT_FOUND, "桌台不存在")
    # 物理删除：桌台会话随桌清理；历史订单/服务呼叫按 table_id 关联桌名，删除前把桌名快照写入记录行，
    # 序列化时行存在优先用实时桌名，行已删则回退快照，历史展示不受影响。
    with db.write() as conn:
        if conn.execute("SELECT 1 FROM orders WHERE store_id=? AND table_id=? AND dining_type='dine_in'"
                        " AND payment_origin='vmq' AND paid_at IS NULL AND status!='cancelled' LIMIT 1",
                        (staff["store_id"], table_id)).fetchone():
            raise ApiError(E_STATUS_CONFLICT, "该桌仍有待结算订单，请完成结算或取消订单后再删除")
        conn.execute("UPDATE orders SET table_name=? WHERE table_id=? AND table_name IS NULL", (table["name"], table_id))
        conn.execute("UPDATE service_calls SET table_name=? WHERE table_id=? AND table_name IS NULL", (table["name"], table_id))
        conn.execute("DELETE FROM table_sessions WHERE table_id=?", (table_id,))
        conn.execute("DELETE FROM dining_tables WHERE id=?", (table_id,))
    return ok({"deleted": table_id})


@router.post("/merchant/tables/{table_id}/release", summary="桌台释放（结账离店）")
def release_table(table_id: str, staff=Depends(require_merchant)):
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (table_id, staff["store_id"]))
    if not table:
        raise ApiError(E_NOT_FOUND, "桌台不存在")
    # 2026-11-12：释放 = 清空本桌本轮经营——未完结（未收款）堂食订单自动取消为 0，
    # 顾客端订单页全部清除不留记录；商家端订单记录与统计保留。有结算锁或已出餐待结算单时拒绝释放。
    cleanup = domain.release_table_orders(staff["store_id"], table_id, staff["id"])
    data = table_dto(db.query_one("SELECT * FROM dining_tables WHERE id=?", (table_id,)))
    data["releaseCleanup"] = cleanup
    return ok(data)


@router.post("/merchant/tables/{table_id}/qrcode/regenerate", summary="重新生成桌台码（旧码立即失效）")
def regenerate_code(table_id: str, request: Request, staff=Depends(require_merchant)):
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (table_id, staff["store_id"]))
    if not table:
        raise ApiError(E_NOT_FOUND, "桌台不存在")
    new_code = short_id("t-", 10)
    db.execute("UPDATE dining_tables SET table_code=?, updated_at=? WHERE id=?", (new_code, now_iso(), table_id))
    row = db.query_one("SELECT * FROM dining_tables WHERE id=?", (table_id,))
    data = table_dto(row)
    data["diningUrl"] = _dining_url(request, new_code)
    return ok(data)


@router.get("/merchant/tables/{table_id}/qrcode", summary="桌台二维码（内容 + 可直接渲染的 SVG）")
def table_qrcode(table_id: str, request: Request, base: Optional[str] = Query(default=None, description="二维码里写入的地址前缀"),
                 staff=Depends(require_merchant)):
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (table_id, staff["store_id"]))
    if not table:
        raise ApiError(E_NOT_FOUND, "桌台不存在")
    url = _dining_url(request, table["table_code"], base)
    base_url = "%s/api/v1/merchant/tables/%s/qrcode" % (client_base_url(request), table_id)
    return ok({
        "tableId": table_id,
        "tableName": table["name"],
        "tableCode": table["table_code"],
        "url": url,
        "svg": qr.render_svg(url, scale=8),
        "pngUrl": base_url + ".png",
        "svgUrl": base_url + ".svg",
        "baseUsed": url.rsplit("/t/", 1)[0],
    })


@router.get("/merchant/tables/{table_id}/qrcode.png", summary="桌台二维码 PNG（打印 / 存相册）")
def table_qrcode_png(table_id: str, request: Request, scale: int = Query(default=12, ge=4, le=40),
                     base: Optional[str] = Query(default=None), token: Optional[str] = Query(default=None)):
    staff = require_merchant_flexible(request, token)
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (table_id, staff["store_id"]))
    if not table:
        raise ApiError(E_NOT_FOUND, "桌台不存在")
    url = _dining_url(request, table["table_code"], base)
    return Response(content=qr.render_png(url, scale=scale), media_type="image/png",
                    headers={"Content-Disposition": 'inline; filename="table-%s.png"' % table["table_code"]})


@router.get("/merchant/tables/{table_id}/qrcode.svg", summary="桌台二维码 SVG")
def table_qrcode_svg(table_id: str, request: Request, base: Optional[str] = Query(default=None),
                     token: Optional[str] = Query(default=None)):
    staff = require_merchant_flexible(request, token)
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (table_id, staff["store_id"]))
    if not table:
        raise ApiError(E_NOT_FOUND, "桌台不存在")
    url = _dining_url(request, table["table_code"], base)
    return Response(content=qr.render_svg(url, scale=10), media_type="image/svg+xml")

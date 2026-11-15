"""顾客端菜单与桌台信息（只读，实时反映售罄 / 上下架 / 改价）。"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response

from .. import db
from ..deps import _bearer, require_table_session
from ..security import load_table_session
from ..seed import TEST_STORE_ID
from ..errors import ApiError, E_NOT_FOUND, E_TABLE_DISABLED, E_TABLE_INVALID, ok
from ..serializers import category_dto, dish_dto, menu_dto, store_dto, table_dto

router = APIRouter()


@router.get("/tables", summary="可选桌台列表（选桌，2026-11-02 需求）")
def list_tables(response: Response, session=Depends(require_table_session)):
    """仅返回当前桌台会话所属门店的启用桌台。"""
    response.headers['Cache-Control'] = 'no-store'
    rows = db.query_all(
        "SELECT * FROM dining_tables WHERE enabled=1 AND store_id=? ORDER BY sort, created_at",
        (session["store_id"],),
    )
    return ok({"tables": [
        {"code": row["table_code"], "id": row["id"], "name": row["name"],
         "status": "dining" if row["status"] == "dining" else "idle"}
        for row in rows
    ]})


@router.get("/session-context", summary="当前会话的桌台和门店信息")
def session_context(response: Response, session=Depends(require_table_session)):
    response.headers['Cache-Control'] = 'no-store'
    table = db.query_one("SELECT * FROM dining_tables WHERE id=? AND store_id=?", (session["table_id"], session["store_id"]))
    store = db.query_one("SELECT * FROM stores WHERE id=?", (session["store_id"],))
    if not table or not store:
        raise ApiError(E_NOT_FOUND, "门店或桌台不存在")
    return ok({"table": table_dto(table), "store": store_dto(store)})


@router.get("/tables/{table_code}", summary="桌台 + 门店信息（扫码落地页用）")
def get_table(table_code: str):
    table = db.query_one("SELECT * FROM dining_tables WHERE table_code=?", (table_code,))
    if not table:
        raise ApiError(E_TABLE_INVALID, "桌台码无效，请重新扫描桌上的二维码")
    if not table["enabled"]:
        raise ApiError(E_TABLE_DISABLED, "该桌台已停用，请联系商家")
    store = db.query_one("SELECT * FROM stores WHERE id=?", (table["store_id"],))
    return ok({"table": table_dto(table), "store": store_dto(store)})


@router.get("/menu", summary="当前门店上架菜单")
def get_menu(request: Request, response: Response, q: Optional[str] = Query(default=None, max_length=60)):
    response.headers['Cache-Control'] = 'no-store'
    token = _bearer(request)
    if token:
        session = load_table_session(token)
        store = db.query_one("SELECT * FROM stores WHERE id=?", (session['store_id'],))
    else:
        store = db.query_one("SELECT * FROM stores WHERE id<>? ORDER BY created_at LIMIT 1", (TEST_STORE_ID,))
    if not store:
        raise ApiError(E_NOT_FOUND, "门店尚未初始化")
    categories = db.query_all(
        "SELECT * FROM categories WHERE store_id=? AND enabled=1 ORDER BY sort, created_at", (store["id"],)
    )
    dishes = db.query_all(
        "SELECT * FROM dishes WHERE store_id=? AND status!='off' ORDER BY sort, created_at", (store["id"],)
    )
    disabled_categories = {row['id'] for row in db.query_all(
        "SELECT id FROM categories WHERE store_id=? AND enabled=0", (store["id"],)
    )}
    keyword = (q or "").strip().lower()
    by_category = {}
    for dish in dishes:
        if dish['category_id'] in disabled_categories:
            continue
        if keyword and keyword not in dish["name"].lower() and keyword not in (dish["description"] or "").lower():
            continue
        by_category.setdefault(dish["category_id"], []).append(dish_dto(dish))

    payload = []
    for category in categories:
        items = by_category.get(category["id"], [])
        if keyword and not items:
            continue
        payload.append(category_dto(category, items))

    # 分类已删除但菜品遗留：兜底归入「其他」
    orphans = [d for cid, group in by_category.items() for d in group
               if cid not in {c["id"] for c in categories}]
    if orphans:
        payload.append({"id": "uncategorized", "name": "其他", "sort": 9999, "enabled": True, "dishes": orphans})

    return ok(menu_dto(store, payload))

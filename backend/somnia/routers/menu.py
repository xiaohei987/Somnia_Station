"""顾客端菜单与桌台信息（只读，实时反映售罄 / 上下架 / 改价）。"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query

from .. import db
from ..errors import ApiError, E_NOT_FOUND, E_TABLE_DISABLED, E_TABLE_INVALID, ok
from ..serializers import category_dto, dish_dto, menu_dto, store_dto, table_dto

router = APIRouter()


@router.get("/tables/{table_code}", summary="桌台 + 门店信息（扫码落地页用）")
def get_table(table_code: str):
    table = db.query_one("SELECT * FROM dining_tables WHERE table_code=?", (table_code,))
    if not table:
        raise ApiError(E_TABLE_INVALID, "桌台码无效，请重新扫描桌上的二维码")
    if not table["enabled"]:
        raise ApiError(E_TABLE_DISABLED, "该桌台已停用，请联系店员")
    store = db.query_one("SELECT * FROM stores WHERE id=?", (table["store_id"],))
    return ok({"table": table_dto(table), "store": store_dto(store)})


@router.get("/menu", summary="当前门店上架菜单")
def get_menu(q: Optional[str] = Query(default=None, max_length=60)):
    store = db.query_one("SELECT * FROM stores ORDER BY created_at LIMIT 1")
    if not store:
        raise ApiError(E_NOT_FOUND, "门店尚未初始化")
    categories = db.query_all(
        "SELECT * FROM categories WHERE store_id=? AND enabled=1 ORDER BY sort, created_at", (store["id"],)
    )
    dishes = db.query_all(
        "SELECT * FROM dishes WHERE store_id=? AND status!='off' ORDER BY sort, created_at", (store["id"],)
    )
    keyword = (q or "").strip().lower()
    by_category = {}
    for dish in dishes:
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

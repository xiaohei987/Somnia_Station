"""商家端菜品与分类管理（店员可维护菜品状态；分类写操作限店长）。"""
from __future__ import annotations

from typing import Optional
import json

from fastapi import APIRouter, Depends, Query

from .. import db, specs
from ..deps import require_manager, require_merchant
from ..errors import ApiError, E_NOT_FOUND, E_PARAM, ok
from ..schemas import CategoryCreate, CategoryUpdate, DishCreate, DishStatus, DishUpdate
from ..serializers import category_dto, dish_dto
from ..utils import now_iso, short_id

router = APIRouter()


# ---------------- 菜品 ----------------
@router.get("/merchant/dishes", summary="全量菜品（含已下架）")
def list_dishes(categoryId: Optional[str] = Query(default=None), keyword: Optional[str] = Query(default=None),
                status: Optional[str] = Query(default=None), staff=Depends(require_merchant)):
    sql = "SELECT * FROM dishes WHERE store_id=?"
    params = [staff["store_id"]]
    if categoryId:
        sql += " AND category_id=?"
        params.append(categoryId)
    if status in ("on", "off", "soldout"):
        sql += " AND status=?"
        params.append(status)
    if keyword:
        sql += " AND name LIKE ?"
        params.append("%%%s%%" % keyword)
    sql += " ORDER BY sort, created_at"
    rows = db.query_all(sql, params)
    return ok({"list": [dish_dto(r, with_admin=True) for r in rows], "total": len(rows)})


@router.post("/merchant/dishes", summary="新增菜品")
def create_dish(body: DishCreate, staff=Depends(require_merchant)):
    category = db.query_one("SELECT * FROM categories WHERE id=? AND store_id=?", (body.categoryId, staff["store_id"]))
    if not category:
        raise ApiError(E_NOT_FOUND, "分类不存在")
    if (body.specs is None) != (body.skus is None):
        raise ApiError(E_PARAM, "规格组与可售组合必须一起提交")
    groups = [group.model_dump() for group in body.specs or []]
    skus = [sku.model_dump() for sku in body.skus or []]
    specs.validate(groups, skus, body.price)
    now = now_iso()
    dish_id = short_id("d", 6)
    db.execute(
        "INSERT INTO dishes (id, store_id, category_id, name, price_cents, image, description, status,"
        " monthly_sales, sort, created_at, updated_at, specs_json, skus_json) VALUES (?,?,?,?,?,?,?,?,0,?,?,?,?,?)",
        (dish_id, staff["store_id"], body.categoryId, body.name.strip(), body.price, body.image or "",
         body.description or "", body.status or "on", body.sort or 0, now, now,
         json.dumps(groups, ensure_ascii=False), json.dumps(skus, ensure_ascii=False)),
    )
    return ok(dish_dto(db.query_one("SELECT * FROM dishes WHERE id=?", (dish_id,)), with_admin=True))


@router.put("/merchant/dishes/{dish_id}", summary="修改菜品")
def update_dish(dish_id: str, body: DishUpdate, staff=Depends(require_merchant)):
    dish = db.query_one("SELECT * FROM dishes WHERE id=? AND store_id=?", (dish_id, staff["store_id"]))
    if not dish:
        raise ApiError(E_NOT_FOUND, "菜品不存在")
    sets = {}
    if (body.specs is None) != (body.skus is None):
        raise ApiError(E_PARAM, "规格组与可售组合必须一起提交")
    groups = [group.model_dump() for group in body.specs] if body.specs is not None else json.loads(dish['specs_json'])
    skus = [sku.model_dump() for sku in body.skus] if body.skus is not None else json.loads(dish['skus_json'])
    specs.validate(groups, skus, body.price if body.price is not None else dish['price_cents'])
    old_groups = json.loads(dish['specs_json'])
    old_skus = json.loads(dish['skus_json'])
    configuration_changed = groups != old_groups or (body.price is not None and body.price != dish['price_cents'])
    if configuration_changed and old_groups and ({s['skuId'] for s in old_skus} & {s['skuId'] for s in skus}):
        raise ApiError(E_PARAM, '规格或价格变更时请为组合使用新编号')
    old_options = {s['skuId']: set(s['optionIds']) for s in old_skus}
    if any(s['skuId'] in old_options and old_options[s['skuId']] != set(s['optionIds']) for s in skus):
        raise ApiError(E_PARAM, '规格组合变更时请使用新编号')
    if body.specs is not None:
        sets['specs_json'] = json.dumps(groups, ensure_ascii=False)
        sets['skus_json'] = json.dumps(skus, ensure_ascii=False)
    if body.name is not None:
        sets["name"] = body.name.strip()
    if body.price is not None:
        sets["price_cents"] = body.price
    if body.categoryId is not None:
        category = db.query_one("SELECT 1 FROM categories WHERE id=? AND store_id=?", (body.categoryId, staff["store_id"]))
        if not category:
            raise ApiError(E_NOT_FOUND, "分类不存在")
        sets["category_id"] = body.categoryId
    if body.image is not None:
        sets["image"] = body.image
    if body.description is not None:
        sets["description"] = body.description
    if body.sort is not None:
        sets["sort"] = body.sort
    if not sets:
        raise ApiError(E_PARAM, "没有需要更新的字段")
    sets["updated_at"] = now_iso()
    assignments = ", ".join("%s=?" % k for k in sets)
    db.execute("UPDATE dishes SET %s WHERE id=?" % assignments, tuple(sets.values()) + (dish_id,))
    return ok(dish_dto(db.query_one("SELECT * FROM dishes WHERE id=?", (dish_id,)), with_admin=True))


@router.patch("/merchant/dishes/{dish_id}/status", summary="上架 / 下架 / 售罄")
def patch_dish_status(dish_id: str, body: DishStatus, staff=Depends(require_merchant)):
    dish = db.query_one("SELECT * FROM dishes WHERE id=? AND store_id=?", (dish_id, staff["store_id"]))
    if not dish:
        raise ApiError(E_NOT_FOUND, "菜品不存在")
    db.execute("UPDATE dishes SET status=?, updated_at=? WHERE id=?", (body.status, now_iso(), dish_id))
    updated = db.query_one("SELECT * FROM dishes WHERE id=?", (dish_id,))
    return ok(dish_dto(updated, with_admin=True))


@router.delete("/merchant/dishes/{dish_id}", summary="删除菜品")
def delete_dish(dish_id: str, staff=Depends(require_manager)):
    dish = db.query_one("SELECT * FROM dishes WHERE id=? AND store_id=?", (dish_id, staff["store_id"]))
    if not dish:
        raise ApiError(E_NOT_FOUND, "菜品不存在")
    db.execute("DELETE FROM dishes WHERE id=?", (dish_id,))
    return ok({"deleted": dish_id})


# ---------------- 分类 ----------------
@router.get("/merchant/categories", summary="分类列表")
def list_categories(staff=Depends(require_merchant)):
    rows = db.query_all("SELECT * FROM categories WHERE store_id=? ORDER BY sort, created_at", (staff["store_id"],))
    result = []
    for row in rows:
        count = db.query_one("SELECT COUNT(*) AS c FROM dishes WHERE category_id=?", (row["id"],))
        item = category_dto(row)
        item["dishCount"] = count["c"] if count else 0
        result.append(item)
    return ok({"list": result, "total": len(result)})


@router.post("/merchant/categories", summary="新增分类（店长）")
def create_category(body: CategoryCreate, staff=Depends(require_manager)):
    now = now_iso()
    category_id = short_id("c", 5)
    db.execute(
        "INSERT INTO categories (id, store_id, name, sort, enabled, created_at, updated_at) VALUES (?,?,?,?,1,?,?)",
        (category_id, staff["store_id"], body.name.strip(), body.sort or 0, now, now),
    )
    return ok(category_dto(db.query_one("SELECT * FROM categories WHERE id=?", (category_id,))))


@router.put("/merchant/categories/{category_id}", summary="编辑分类（店长）")
def update_category(category_id: str, body: CategoryUpdate, staff=Depends(require_manager)):
    category = db.query_one("SELECT * FROM categories WHERE id=? AND store_id=?", (category_id, staff["store_id"]))
    if not category:
        raise ApiError(E_NOT_FOUND, "分类不存在")
    sets = {}
    if body.name is not None:
        sets["name"] = body.name.strip()
    if body.sort is not None:
        sets["sort"] = body.sort
    if body.enabled is not None:
        sets["enabled"] = 1 if body.enabled else 0
    if not sets:
        raise ApiError(E_PARAM, "没有需要更新的字段")
    sets["updated_at"] = now_iso()
    assignments = ", ".join("%s=?" % k for k in sets)
    db.execute("UPDATE categories SET %s WHERE id=?" % assignments, tuple(sets.values()) + (category_id,))
    return ok(category_dto(db.query_one("SELECT * FROM categories WHERE id=?", (category_id,))))


@router.delete("/merchant/categories/{category_id}", summary="删除分类（店长，分类下菜品转下架）")
def delete_category(category_id: str, staff=Depends(require_manager)):
    category = db.query_one("SELECT * FROM categories WHERE id=? AND store_id=?", (category_id, staff["store_id"]))
    if not category:
        raise ApiError(E_NOT_FOUND, "分类不存在")
    now = now_iso()
    db.execute("UPDATE dishes SET status='off', updated_at=? WHERE category_id=?", (now, category_id))
    db.execute("DELETE FROM categories WHERE id=?", (category_id,))
    return ok({"deleted": category_id})

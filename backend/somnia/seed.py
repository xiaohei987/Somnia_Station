"""种子数据：一家演示门店（含账号、桌台、分类、菜品），幂等执行。"""
from __future__ import annotations

from typing import List, Tuple

from . import db, security
from .utils import now_iso, short_id

STORE_ID = "s01"

CATEGORIES: List[Tuple[str, str, int]] = [
    ("c01", "招牌推荐", 1),
    ("c02", "热菜", 2),
    ("c03", "凉菜小食", 3),
    ("c04", "主食", 4),
    ("c05", "饮品", 5),
]

DISHES = [
    # (id, 分类, 名称, 单价分, 描述, 状态, 月销, 排序)
    ("d1001", "c01", "水煮鱼", 5800, "现杀草鱼，麻辣鲜香，两人份", "on", 321, 1),
    ("d1002", "c01", "蒜香排骨", 4800, "外酥里嫩，蒜香浓郁", "on", 268, 2),
    ("d1003", "c01", "干锅牛蛙", 6800, "香辣入味，配土豆片", "on", 199, 3),
    ("d2001", "c02", "宫保鸡丁", 3800, "花生米酥脆，微辣", "on", 452, 1),
    ("d2002", "c02", "青椒肉丝", 3200, "本地青椒，猪肉丝滑嫩", "on", 388, 2),
    ("d2003", "c02", "麻婆豆腐", 2600, "嫩豆腐，郫县豆瓣", "on", 301, 3),
    ("d2004", "c02", "番茄炒蛋", 2400, "酸甜下饭", "on", 512, 4),
    ("d2005", "c02", "酸菜鱼", 6200, "老坛酸菜，微酸微辣", "soldout", 287, 5),
    ("d3001", "c03", "凉拌黄瓜", 1600, "蒜香爽脆", "on", 233, 1),
    ("d3002", "c03", "口水鸡", 3200, "藤椒红油，冰鲜", "on", 176, 2),
    ("d3003", "c03", "炸春卷", 1800, "酥脆，6 只装", "on", 142, 3),
    ("d4001", "c04", "米饭", 300, "东北大米，一碗", "on", 1203, 1),
    ("d4002", "c04", "手工馒头", 200, "现蒸，2 个", "on", 410, 2),
    ("d4003", "c04", "担担面", 2200, "芝麻酱香，微辣", "on", 265, 3),
    ("d5001", "c05", "酸梅汤", 800, "冰镇，解腻", "soldout", 533, 1),
    ("d5002", "c05", "鲜榨橙汁", 1200, "当日鲜榨", "on", 288, 2),
    ("d5003", "c05", "可乐", 500, "冰镇 330ml", "on", 640, 3),
    ("d5004", "c05", "热茶", 300, "免费续水", "on", 199, 4),
]

TABLES = [("3号桌", "t-a1b2c3"), ("4号桌", "t-d4e5f6"), ("5号桌", "t-g7h8i9"),
          ("6号桌", "t-j1k2l3"), ("7号桌", "t-m4n5o6"), ("8号桌", "t-p7q8r9")]

STAFF = [
    ("manager", "manager123", "李店长", "manager"),
    ("staff", "staff123", "小王", "staff"),
]


def seed() -> dict:
    if db.query_one("SELECT 1 FROM stores WHERE id=?", (STORE_ID,)):
        return {"seeded": False, "reason": "existing store found"}

    now = now_iso()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO stores (id, name, announcement, open_time, close_time, theme_color, default_diners,"
            " payment_mode, phone, address, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (STORE_ID, "和风小馆（演示店）", "扫码点餐 · 全程无需等待 · 高峰期请耐心等候 15 分钟",
             "09:00", "23:00", "#ff6b35", 2, "offline", "010-0000-0000", "示例市示例区示例路 1 号", now, now),
        )
        for username, password, display, role in STAFF:
            conn.execute(
                "INSERT INTO staff (id, store_id, username, password_hash, display_name, role, active, created_at)"
                " VALUES (?,?,?,?,?,?,1,?)",
                (short_id("st", 6), STORE_ID, username, security.hash_password(password), display, role, now),
            )
        for index, (name, code) in enumerate(TABLES, start=1):
            conn.execute(
                "INSERT INTO dining_tables (id, store_id, name, table_code, seats, status, enabled, sort, created_at, updated_at)"
                " VALUES (?,?,?,?,?,'free',1,?,?,?)",
                (short_id("tb", 8), STORE_ID, name, code, 4, index, now, now),
            )
        for category_id, name, sort in CATEGORIES:
            conn.execute(
                "INSERT INTO categories (id, store_id, name, sort, enabled, created_at, updated_at) VALUES (?,?,?,?,1,?,?)",
                (category_id, STORE_ID, name, sort, now, now),
            )
        for dish_id, category_id, name, price, description, status, sales, sort in DISHES:
            conn.execute(
                "INSERT INTO dishes (id, store_id, category_id, name, price_cents, image, description, status,"
                " monthly_sales, sort, created_at, updated_at) VALUES (?,?,?,?,?,'',?,?,?,?,?,?)",
                (dish_id, STORE_ID, category_id, name, price, description, status, sales, sort, now, now),
            )
    return {"seeded": True, "store": "和风小馆（演示店）", "accounts": ["manager/manager123", "staff/staff123"]}

"""种子数据：演示门店（XX 烧烤）含账号、桌台、分类、菜品与辣度规格，幂等执行。

演示数据集以顾客端 mock（web/lib/core/mock/mock_adapter.dart，ADR-0004 D8）为唯一权威：
5 分类 52 道菜（d3001–d3052），金额整数分，全部在售菜品带必选辣度规格（零差价），
干鱿鱼 d3032 售罄演示。图片口径与 mock 一致：全部为工程内本地图 /images/menu/…，
随 Flutter 构建产物同源提供（原外链图床有 Referer 防盗链，且 CanvasKit 下跨域
加载被 CORS 拦截，2026-11-07 起不再使用 https 直链）。桌台保持既有 6 桌编码
（不迁移 mock 演示码）。
"""
from __future__ import annotations

import json

from typing import List, Tuple

from . import db, security
from .utils import now_iso, short_id

STORE_ID = "s01"
TEST_STORE_ID = "somnia_isolated_test_store"

CATEGORIES: List[Tuple[str, str, int]] = [
    ("c01", "牛羊猪肉串", 1),
    ("c02", "鸡鸭串", 2),
    ("c03", "海鲜鱼串", 3),
    ("c04", "蔬菜菌菇", 4),
    ("c05", "主食小吃", 5),
]

# (id, 分类, 名称, 单价分, 图片, 描述, 月销, 状态)
DISHES: List[Tuple[str, str, str, int, str, str, int, str]] = [
    # ---------- 牛羊猪肉串 ----------
    ("d3001", "c01", "香菜牛肉", 500, "/images/menu/beef1.jpg", "牛肉卷香菜，招牌", 512, "on"),
    ("d3002", "c01", "紫苏牛肉", 500, "/images/menu/beef2.jpg", "紫苏叶卷牛肉", 187, "on"),
    ("d3003", "c01", "泡椒牛肉", 500, "/images/menu/beef4.jpg", "泡椒夹心", 165, "on"),
    ("d3004", "c01", "肥牛", 400, "/images/menu/beef5.jpg", "", 243, "on"),
    ("d3005", "c01", "瘦牛", 300, "/images/menu/beef6.jpg", "", 198, "on"),
    ("d3006", "c01", "牛肋条", 500, "/images/menu/beef7.jpg", "带筋肋条", 156, "on"),
    ("d3007", "c01", "牛百叶", 500, "/images/menu/beef9.jpg", "", 88, "on"),
    ("d3008", "c01", "胸口油", 500, "/images/menu/pork4.jpg", "脆弹耐嚼", 97, "on"),
    ("d3009", "c01", "猪鞭", 400, "/images/menu/pork1.jpg", "", 76, "on"),
    ("d3010", "c01", "猪眼", 1000, "/images/menu/beef8.jpg", "重口味首选", 54, "on"),
    ("d3011", "c01", "隔山肉", 400, "/images/menu/pork2.jpg", "", 61, "on"),
    ("d3012", "c01", "五花", 400, "/images/menu/pork3.jpg", "肥瘦相间", 389, "on"),
    ("d3013", "c01", "小肠", 400, "/images/menu/pork5.jpg", "", 132, "on"),
    ("d3014", "c01", "猪雪花", 500, "/images/menu/pork6.jpg", "雪花纹理", 84, "on"),
    ("d3015", "c01", "脆肚", 400, "/images/menu/beef10.jpg", "", 59, "on"),
    ("d3016", "c01", "排骨肉", 600, "/images/menu/beef2.jpg", "", 143, "on"),
    ("d3017", "c01", "羊肉", 300, "/images/menu/lambA.jpg", "炭火现烤", 335, "on"),
    # ---------- 鸡鸭串 ----------
    ("d3018", "c02", "鸡爪", 400, "/images/menu/chickenFeet1.jpg", "", 176, "on"),
    ("d3019", "c02", "鸡尖", 300, "/images/menu/chickenFeet2.jpg", "", 154, "on"),
    ("d3020", "c02", "鸡脚筋", 400, "/images/menu/cartilage1.jpg", "脆骨", 118, "on"),
    ("d3021", "c02", "大翅", 900, "/images/menu/chickenFeet3.jpg", "整只", 201, "on"),
    ("d3022", "c02", "中翅", 1000, "/images/menu/cartilage3.jpg", "整只", 233, "on"),
    ("d3023", "c02", "掌中宝", 400, "/images/menu/cartilage2.jpg", "", 287, "on"),
    ("d3024", "c02", "鸭肾", 400, "/images/menu/lambB.jpg", "弹牙", 92, "on"),
    # ---------- 海鲜鱼串 ----------
    ("d3025", "c03", "鱼腩", 400, "/images/menu/fish1.jpg", "", 85, "on"),
    ("d3026", "c03", "鱼尾", 600, "/images/menu/fish2.jpg", "", 71, "on"),
    ("d3027", "c03", "鱿鱼片", 400, "/images/menu/squid1.png", "", 169, "on"),
    ("d3028", "c03", "鱿鱼须", 500, "/images/menu/squid2.jpg", "", 192, "on"),
    ("d3029", "c03", "虾", 500, "/images/menu/squid4.jpg", "", 224, "on"),
    ("d3030", "c03", "鸡皮虾", 500, "/images/menu/octopus2.jpg", "", 103, "on"),
    ("d3031", "c03", "秋刀鱼", 1000, "/images/menu/fish3.jpg", "整条烤制", 128, "on"),
    ("d3032", "c03", "干鱿鱼", 1500, "/images/menu/squid3.jpg", "整条烤制", 96, "soldout"),
    ("d3033", "c03", "章鱼饼", 500, "/images/menu/octopus1.jpg", "", 87, "on"),
    ("d3034", "c03", "鱼翅", 500, "/images/menu/fish4.jpg", "", 66, "on"),
    ("d3035", "c03", "多味鱼", 400, "/images/menu/fish1.jpg", "", 74, "on"),
    # ---------- 蔬菜菌菇 ----------
    ("d3036", "c04", "玉米", 400, "/images/menu/corn1.jpg", "一扎", 341, "on"),
    ("d3037", "c04", "豆皮", 200, "/images/menu/corn2.jpg", "", 276, "on"),
    ("d3038", "c04", "韭菜", 200, "/images/menu/chive1.jpg", "经典素串", 465, "on"),
    ("d3039", "c04", "韭黄", 300, "/images/menu/chive2.jpg", "", 112, "on"),
    ("d3040", "c04", "韭花", 300, "/images/menu/chive3.jpg", "", 98, "on"),
    ("d3041", "c04", "娃娃菜", 200, "/images/menu/corn3.jpg", "", 187, "on"),
    ("d3042", "c04", "西葫芦", 200, "/images/menu/chive4.jpg", "", 89, "on"),
    ("d3043", "c04", "辣椒", 300, "/images/menu/chive2.jpg", "", 76, "on"),
    ("d3044", "c04", "香菇", 300, "/images/menu/corn2.jpg", "", 134, "on"),
    ("d3045", "c04", "金针菇", 200, "/images/menu/chive4.jpg", "", 258, "on"),
    ("d3046", "c04", "油麦菜", 200, "/images/menu/corn3.jpg", "", 67, "on"),
    ("d3047", "c04", "茄子", 1000, "/images/menu/eggplant1.jpg", "整只烤制，蒜蓉", 312, "on"),
    ("d3048", "c04", "芋头", 300, "/images/menu/corn1.jpg", "", 58, "on"),
    # ---------- 主食小吃 ----------
    ("d3049", "c05", "年糕", 200, "/images/menu/octopus3.jpg", "软糯焦香", 219, "on"),
    ("d3050", "c05", "面筋", 200, "/images/menu/lambD.jpg", "", 296, "on"),
    ("d3051", "c05", "火腿肠", 300, "/images/menu/lambE.jpg", "整根烤制", 175, "on"),
    ("d3052", "c05", "热狗", 200, "/images/menu/lambC.jpg", "", 143, "on"),
]

TABLES = [("3号桌", "t-a1b2c3"), ("4号桌", "t-d4e5f6"), ("5号桌", "t-g7h8i9"),
          ("6号桌", "t-j1k2l3"), ("7号桌", "t-m4n5o6"), ("8号桌", "t-p7q8r9")]

STAFF = [
    # 统一商家账号（ADR-0003）：只播种一个商家账号，不再创建店员角色账号
    ("manager", "manager123", "演示商家", "manager"),
]


def _spicy(dish_id: str, price: int) -> Tuple[str, str]:
    """生成与 mock `_spicySpecs` / `_spicySkus` 一致的规格 JSON（skuId = <dishId>-bland|-mid|-hot）。"""
    specs = [{
        "groupId": "sg-spicy",
        "name": "辣度",
        "required": True,
        "options": [
            {"id": "op-bland", "name": "不辣", "priceDelta": 0},
            {"id": "op-mid", "name": "微辣", "priceDelta": 0},
            {"id": "op-hot", "name": "中辣", "priceDelta": 0},
        ],
    }]
    skus = [{"skuId": "%s-%s" % (dish_id, suffix), "optionIds": ["op-" + suffix], "price": price}
            for suffix in ("bland", "mid", "hot")]
    return json.dumps(specs, ensure_ascii=False), json.dumps(skus, ensure_ascii=False)


def seed() -> dict:
    if db.query_one("SELECT 1 FROM stores WHERE id=?", (STORE_ID,)):
        return {"seeded": False, "reason": "existing store found"}

    now = now_iso()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO stores (id, name, announcement, open_time, close_time, theme_color, default_diners,"
            " payment_mode, phone, address, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (STORE_ID, "XX 烧烤", "今日推荐：香菜牛肉 / 掌中宝 / 烤韭菜；本店支持线下收款",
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
        for dish_id, category_id, name, price, image, description, sales, status in DISHES:
            specs_json, skus_json = _spicy(dish_id, price)
            conn.execute(
                "INSERT INTO dishes (id, store_id, category_id, name, price_cents, image, description, specs_json,"
                " skus_json, status, monthly_sales, sort, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (dish_id, STORE_ID, category_id, name, price, image, description, specs_json,
                 skus_json, status, sales, 0, now, now),
            )
    return {"seeded": True, "store": "XX 烧烤", "accounts": ["manager/manager123"]}


def deactivate_staff_accounts() -> dict:
    """统一商家账号存量迁移（ADR-0003 / F-M011）：停用遗留的店员角色账号并撤销其全部登录会话。

    仅对已存部署中的历史 staff 行生效（新部署不再播种店员账号，此处幂等空转）；
    保留 staff 行（历史操作人、订单与审计关联不变），仅停用并撤销会话。
    """
    with db.write() as conn:
        staff_ids = [row["id"] for row in conn.execute("SELECT id FROM staff WHERE role='staff'").fetchall()]
        revoked = 0
        if staff_ids:
            conn.execute("UPDATE staff SET active=0 WHERE role='staff'")
            placeholders = ",".join("?" * len(staff_ids))
            cursor = conn.execute(
                "UPDATE merchant_sessions SET revoked=1 WHERE revoked=0 AND staff_id IN (%s)" % placeholders,
                staff_ids,
            )
            revoked = cursor.rowcount
    return {"deactivated": len(staff_ids), "revokedSessions": revoked}


def _backfill_tester_dish_images(conn) -> int:
    """测试门店演示菜品补齐图片（004 统一测试员与店长页面）：测试门店建立时
    历史版本丢弃了图片字段，导致测试员视角菜品全部无图。仅回填「与演示菜品
    同名且图片为空」的行，不覆盖已设置的图片，也不动名称、价格等其他字段。"""
    demo = {name: image for _, _, name, _, image, _, _, _ in DISHES if image}
    rows = conn.execute(
        "SELECT id, name FROM dishes WHERE store_id=? AND (image='' OR image IS NULL)",
        (TEST_STORE_ID,)).fetchall()
    now = now_iso()
    updated = 0
    for row in rows:
        image = demo.get(row["name"])
        if image:
            conn.execute("UPDATE dishes SET image=?, updated_at=? WHERE id=?", (image, now, row["id"]))
            updated += 1
    return updated


def seed_tester() -> dict:
    """Create the isolated test store once, including on existing installations.

    Never take over an existing username or store, or reset test data at startup.
    """
    with db.write() as conn:
        user = conn.execute("SELECT * FROM staff WHERE username=?", ("test",)).fetchone()
        store = conn.execute("SELECT * FROM stores WHERE id=?", (TEST_STORE_ID,)).fetchone()
        if user or store:
            if user and store and user["store_id"] == TEST_STORE_ID:
                backfilled = _backfill_tester_dish_images(conn)
                return {"seeded": False, "reason": "tester already exists", "imagesBackfilled": backfilled}
            return {"seeded": False, "reason": "test username or store ID already in use"}
        now = now_iso()
        conn.execute("INSERT INTO stores (id,name,announcement,payment_mode,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                     (TEST_STORE_ID, "测试门店", "测试环境，请勿用于真实经营", "offline", now, now))
        conn.execute("INSERT INTO staff (id,store_id,username,password_hash,display_name,role,active,created_at) VALUES (?,?,?,?,?,?,1,?)",
                     (short_id("st", 6), TEST_STORE_ID, "test", security.hash_password("test123?"), "测试员", "manager", now))
        categories = {}
        for old_id, name, sort in CATEGORIES:
            category_id = short_id("tc", 12)
            categories[old_id] = category_id
            conn.execute("INSERT INTO categories (id,store_id,name,sort,enabled,created_at,updated_at) VALUES (?,?,?,?,1,?,?)",
                         (category_id, TEST_STORE_ID, name, sort, now, now))
        for _, category_id, name, price, image, description, _, status in DISHES:
            dish_id = short_id("td", 12)
            specs_json, skus_json = _spicy(dish_id, price)
            conn.execute(
                "INSERT INTO dishes (id,store_id,category_id,name,price_cents,image,description,specs_json,skus_json,status,monthly_sales,sort,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,0,?,?,?)",
                (dish_id, TEST_STORE_ID, categories[category_id], name, price, image, description,
                 specs_json, skus_json, status, 0, now, now))
        for index, (name, _) in enumerate(TABLES, 1):
            conn.execute("INSERT INTO dining_tables (id,store_id,name,table_code,seats,status,enabled,sort,created_at,updated_at) VALUES (?,?,?,?,4,'free',1,?,?,?)",
                         (short_id("tb", 12), TEST_STORE_ID, name, short_id("test", 16), index, now, now))
    return {"seeded": True}

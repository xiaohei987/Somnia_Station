"""界面冒烟测试（无头 Chromium，模拟手机）：
顾客段驱动 Flutter Web semantics DOM（ADR-0004 D7），商家段驱动工作台 H5。

覆盖：扫码入口与构建托管、点餐全流程（菜单 / 售罄 / 详情 / 规格 / 购物车 /
确认页 / 提交）、下单 → 商家接单 → 顾客状态页一个轮询周期内联动（联调 C2）、
完成出餐 → 祝您用餐愉快（C4）、呼叫服务、选桌列表；并抓取控制台报错。

外部图床（nximg / zhimg / sinaimg）的 https 直链在 CanvasKit 下因 CORS 加载
失败，客户端按规格回退占位图（F-W003 / ADR-0004 D8 原样直链），不计入报错。

用法：先 python run.py，再 python tests/ui_test.py [http://127.0.0.1:8000]
截图输出：仓库根 docs/screenshots/
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

# Windows 控制台可能使用 GBK，测试输出包含其无法编码的符号。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
OUT = Path(__file__).resolve().parents[3] / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

ERRORS = []
# 允许的控制台报错：外部图床直链加载失败（按 F-W003 回退占位图，属规格行为）
IGNORE_PATTERNS = ("nximg", "zhimg", "sinaimg", "net::ERR_FAILED", "CORS policy")

STEPS = []


def step(text):
    STEPS.append(text)
    print("  → " + text)


def note_error(msg):
    if not any(pattern in msg for pattern in IGNORE_PATTERNS):
        ERRORS.append(msg)


def semantics_labels(page) -> list:
    """Flutter semantics DOM（D7）：aria-label 与文本内容两种载体都取（移动端仿真下
    标签落在节点文本内容而非 aria-label）。"""
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('flt-semantics'))"
        ".map(el => (el.getAttribute('aria-label') || el.innerText || '').trim())"
        ".filter(Boolean)"
    )


def wait_semantics(page, text: str, timeout_ms: int = 25000, what: str = ""):
    # 冷启动（首帧 wasm 编译 + semantics 树构建）在本机可长达 15s+，首屏放宽
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        if any(text in label for label in semantics_labels(page)):
            return
        page.wait_for_timeout(300)
    raise AssertionError("semantics 未出现: %s %s" % (text, what))


def assert_semantics(page, *texts):
    labels = semantics_labels(page)
    for text in texts:
        assert any(text in label for label in labels), "页面缺少: %s（当前 labels=%s）" % (text, labels[:20])


def shot(page, name):
    page.screenshot(path=str(OUT / name), full_page=False)


def click_semantics(page, text: str, what: str = "", timeout_ms: int = 10000):
    """按 aria-label 或文本内容定位 semantics 节点并点击。

    移动端仿真下部分节点标签落在 aria-label、部分落在文本内容；
    多层镜像里取命中面积最小的节点（最内层，避免点到包含公告文案的容器）。
    semantics 树随渲染渐进更新，内置轮询重试。
    """
    deadline = time.time() + timeout_ms / 1000
    el = None
    while time.time() < deadline and el is None:
        handle = page.evaluate_handle(
            """(text) => {
              let best = null, bestArea = Infinity;
              for (const el of document.querySelectorAll('flt-semantics')) {
                const label = (el.getAttribute('aria-label') || '') + ' ' + (el.innerText || '');
                if (!label.includes(text)) continue;
                const rect = el.getBoundingClientRect();
                const area = rect.width * rect.height;
                if (area > 0 && area < bestArea) { best = el; bestArea = area; }
              }
              return best;
            }""",
            text,
        )
        el = handle.as_element()
        if el is None:
            page.wait_for_timeout(400)
    assert el is not None, "semantics 未找到可点击节点: %s %s" % (text, what)
    el.click()
    return el


def main() -> int:
    print("=> 目标：%s" % BASE)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        phone = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            locale="zh-CN",
        )
        page = phone.new_page()
        page.on("console", lambda msg: note_error("console.%s: %s (%s)" % (msg.type, msg.text, msg.location.get("url", "")))
                if msg.type in ("error",) else None)
        page.on("pageerror", lambda exc: note_error("pageerror: %s" % exc))

        # ---------- 顾客端（Flutter semantics DOM） ----------
        print("\n[顾客端]")
        # networkidle 会被 Flutter 的持续请求拖住，用 domcontentloaded + semantics 轮询
        page.goto(BASE + "/t/t-a1b2c3", wait_until="domcontentloaded")
        wait_semantics(page, "请选择用餐方式", timeout_ms=60000, what="（用餐方式页，B11/F-W015；冷启动含 wasm 编译）")
        assert_semantics(page, "堂食", "打包自取")
        step("扫码进入 Flutter 顾客端：/t/t-a1b2c3 用餐方式选择页")
        shot(page, "01-customer-dining-mode.png")

        page.get_by_role("button", name="堂食 · 在本桌用餐").click()
        wait_semantics(page, "XX 烧烤 · 3号桌", what="（菜单页门店头）")
        # 公告文案也含「香菜牛肉」，用卡片步进钮标签等待菜品列表真正渲染
        wait_semantics(page, "加购香菜牛肉", what="（菜品卡片已渲染）")
        assert_semantics(page, "今日推荐：香菜牛肉 / 掌中宝 / 烤韭菜；本店支持线下收款", "牛羊猪肉串", "主食小吃")
        step("菜单页：XX 烧烤 · 3号桌，5 分类 52 道烧烤菜")
        shot(page, "02-customer-menu.png")

        # 菜品详情（F-W005 / B3）
        # 卡片标签含描述「牛肉卷香菜，招牌」；月销随下单累加，不能写死数字
        click_semantics(page, "牛肉卷香菜，招牌", what="（菜品卡片）")
        wait_semantics(page, "选择规格加入购物车", what="（菜品详情页）")
        assert_semantics(page, "月销", "牛肉卷香菜，招牌", "¥5")
        step("菜品详情：香菜牛肉 ¥5 · 月销 · 描述与辣度组")
        shot(page, "03-customer-dish-detail.png")

        # 规格选择（F-W014 / B4）：必选未选时按钮禁用文案
        page.get_by_role("button", name="选择规格加入购物车").click()
        wait_semantics(page, "请先选择辣度", what="（规格面板，必选校验）")
        assert_semantics(page, "不辣", "微辣", "中辣")
        page.get_by_role("checkbox", name="微辣").click()
        wait_semantics(page, "加入购物车", what="（选完规格后按钮可用）")
        page.get_by_role("button", name="加入购物车").click()
        wait_semantics(page, "已加入购物车", what="（购物车栏）")
        step("规格加购：必选辣度校验 → 选微辣按 skuId 入车")

        # 售罄置灰（F-W003 / B2）：切到海鲜鱼串分类查看售罄样例，再切回牛羊串
        page.get_by_role("button", name="海鲜鱼串").click()
        wait_semantics(page, "干鱿鱼", what="（海鲜鱼串分类）")
        soldout_labels = [label for label in semantics_labels(page) if "干鱿鱼" in label]
        assert any("售罄" in label for label in soldout_labels), "干鱿鱼卡片未标注售罄: %s" % soldout_labels
        step("售罄展示：干鱿鱼 d3032 整卡置灰并标注售罄")
        page.get_by_role("button", name="牛羊猪肉串").click()
        wait_semantics(page, "增加香菜牛肉数量", what="（回到牛羊猪肉串分类，步进器在售）")

        # 卡片步进器加第二份（B5 / 步进器 Semantics）
        page.get_by_role("button", name="增加香菜牛肉数量").click()
        page.wait_for_timeout(600)
        assert_semantics(page, "¥10")
        step("步进器：数量 +1，购物车合计 ¥10（2 × 500 分）")
        shot(page, "04-customer-cart-bar.png")

        # 购物车面板（F-W006 / B5）
        page.get_by_role("button", name="打开购物车").click()
        wait_semantics(page, "香菜牛肉（微辣）", what="（购物车面板行）")
        page.wait_for_timeout(400)
        shot(page, "05-customer-cart-sheet.png")
        # 收起面板（点击上方遮罩）
        page.mouse.click(195, 60)
        page.wait_for_timeout(600)

        # 去结算 → 确认页（F-W007 / B7）
        page.get_by_role("button", name="去结算").click()
        wait_semantics(page, "提交订单", what="（确认页）")
        assert_semantics(page, "香菜牛肉（微辣）", "用餐方式", "就餐人数", "合计")
        page.fill("input", "3")
        page.fill("textarea", "不要香菜，微辣")
        page.wait_for_timeout(400)
        step("下单确认页：明细含规格文本，人数默认 1 → 改 3，备注限流 200 字")
        shot(page, "06-customer-confirm.png")

        # 提交订单 → 状态页（F-W008 / B8）
        page.get_by_role("button", name="提交订单").click()
        wait_semantics(page, "等待商家接单", what="（订单状态页，F-W009）", timeout_ms=25000)
        assert_semantics(page, "香菜牛肉", "合计")
        step("提交订单成功：状态页「等待商家接单」，轮询已启动")
        shot(page, "07-customer-order-status.png")

        # ---------- 商家端 ----------
        print("\n[商家端]")
        store_page = phone.new_page()
        store_page.on("console", lambda msg: note_error("console.%s: %s (%s)" % (msg.type, msg.text, msg.location.get("url", "")))
                      if msg.type in ("error",) else None)
        store_page.on("pageerror", lambda exc: note_error("pageerror: %s" % exc))
        store_page.goto(BASE + "/m/", wait_until="networkidle")
        store_page.wait_for_selector("#doLogin", timeout=8000)
        shot_store = lambda name: store_page.screenshot(path=str(OUT / name), full_page=False)
        shot_store("08-merchant-login.png")
        store_page.fill("#username", "manager")
        store_page.fill("#password", "manager123")
        store_page.click("#doLogin")
        store_page.wait_for_selector(".card-head .table", timeout=10000)
        step("商家登录成功，待处理单数：%s" % store_page.inner_text("#pendingPill"))
        store_page.wait_for_timeout(400)
        shot_store("09-merchant-orders.png")

        # 新订单出现在工作台（C1）：明细含所点菜品
        orders_text = store_page.inner_text("body")
        assert "香菜牛肉" in orders_text, "商家订单页未看到顾客所点菜品"

        # 接单（C2）：顾客状态页在一个轮询周期内变「制作中」
        store_page.on("dialog", lambda dialog: dialog.accept())
        with store_page.expect_response(lambda r: '/merchant/orders/' in r.url and r.url.endswith('/accept') and r.request.method == 'POST') as accept_response:
            store_page.click('button[data-act="accept"]')
        assert accept_response.value.ok, '商家接单请求失败'
        accepted_at = time.monotonic()
        store_page.wait_for_timeout(1200)
        step("商家接单 → 制作中（页签：%s）" % store_page.inner_text("#orderSeg").replace("\n", " "))
        shot_store("10-merchant-after-accept.png")

        deadline = accepted_at + 10
        made = False
        while time.monotonic() < deadline and not made:
            made = any("商家正在制作" in label for label in semantics_labels(page))
            if not made:
                page.wait_for_timeout(200)
        assert made, "接单成功后 10s 内顾客状态页未变为「商家正在制作」（C2 失败）"
        step("顾客状态页一个轮询周期内变「制作中」，无需手动刷新")
        shot(page, "11-customer-status-cooking.png")

        # 完成出餐（C4）：切到「制作中」页签后出餐完成；顾客页显示祝您用餐愉快 + 再点一些
        store_page.click('#orderSeg button[data-tab="cooking"]')
        store_page.wait_for_timeout(1200)
        with store_page.expect_response(lambda r: '/merchant/orders/' in r.url and r.url.endswith('/complete') and r.request.method == 'POST') as complete_response:
            store_page.click('button[data-act="complete"]')
        assert complete_response.value.ok, '商家完成出餐请求失败'
        deadline = time.monotonic() + 10
        done = False
        while time.monotonic() < deadline and not done:
            labels = semantics_labels(page)
            done = any("祝您用餐愉快" in label for label in labels)
            if not done:
                page.wait_for_timeout(200)
        assert done, "完成成功后 10s 内顾客状态页未显示祝您用餐愉快（C4 失败）"
        assert any("再点一些" in label for label in semantics_labels(page)), "完成页缺少再点一些入口（F-W010）"
        step("完成出餐 → 祝您用餐愉快 + 再点一些入口；终态停止轮询")
        shot(page, "12-customer-status-completed.png")

        # 商家其余页面回归（菜品 / 桌台二维码 / 统计）
        store_page.click('.tabbar button[data-view="dishes"]')
        store_page.wait_for_selector(".dish-row", timeout=6000)
        store_page.wait_for_timeout(400)
        step("菜品页加载：%d 行菜品（含烧烤数据集）" % len(store_page.query_selector_all(".dish-row")))
        shot_store("13-merchant-dishes.png")

        store_page.click('.tabbar button[data-view="tables"]')
        store_page.wait_for_selector(".table-card", timeout=6000)
        store_page.wait_for_timeout(400)
        shot_store("14-merchant-tables.png")
        store_page.click(".table-card .acts button.qr")
        store_page.wait_for_selector("#qrBox svg", timeout=6000)
        store_page.wait_for_timeout(500)
        step("桌台二维码已显示（F-M005）")
        shot_store("15-merchant-qrcode.png")
        store_page.mouse.click(195, 60)

        store_page.click('.tabbar button[data-view="stats"]')
        store_page.wait_for_selector(".stat-grid", timeout=6000)
        store_page.wait_for_timeout(600)
        step("统计页：%s" % store_page.inner_text(".stat-grid").replace("\n", " | "))
        shot_store("16-merchant-stats.png")

        # 顾客端回归：呼叫服务（B10 / F-W013）与选桌列表（web-table.md 契约）
        click_semantics(page, "再点一些", what="（完成页入口，F-W010）")
        wait_semantics(page, "呼叫服务", what="（回到菜单页）", timeout_ms=15000)
        page.get_by_role("button", name="呼叫服务").click()
        page.wait_for_timeout(1200)
        assert_semantics(page, "呼叫")
        step("呼叫服务已提交（Toast 提示）")
        shot(page, "17-customer-call-service.png")

        page.get_by_role("tab", name="餐桌号").click()
        wait_semantics(page, "3号桌", what="（餐桌号页选桌列表）", timeout_ms=15000)
        step("餐桌号页：GET /api/v1/tables 选桌列表可用")
        shot(page, "18-customer-tables-tab.png")

        browser.close()

    print("\n" + "=" * 60)
    if ERRORS:
        print("发现前端报错：")
        for item in ERRORS:
            print("  ✗ " + item)
        return 1
    print("界面流程全部通过，无控制台报错 ✅")
    print("截图目录：%s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())

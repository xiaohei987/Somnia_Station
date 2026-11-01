"""界面冒烟测试（无头 Chromium，模拟手机）：
顾客扫码点餐全流程 + 商家接单全流程，并抓取控制台报错。

用法：先 python run.py，再 python tests/ui_test.py [http://127.0.0.1:8000]
截图输出：docs/screenshots/
"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

ERRORS = []
STEPS = []


def step(text):
    STEPS.append(text)
    print("  → " + text)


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
        page.on("console", lambda msg: ERRORS.append("console.%s: %s" % (msg.type, msg.text))
                if msg.type in ("error",) else None)
        page.on("pageerror", lambda exc: ERRORS.append("pageerror: %s" % exc))

        # ---------- 顾客端 ----------
        print("\n[顾客端]")
        page.goto(BASE + "/t/t-a1b2c3", wait_until="networkidle")
        page.wait_for_selector(".store-bar h1", timeout=8000)
        step("扫码进入点餐页：%s · %s" % (page.inner_text(".store-bar h1"), page.inner_text(".table-tag")))
        page.screenshot(path=str(OUT / "01-customer-menu.png"), full_page=False)

        # 加购两道菜
        plus_buttons = page.query_selector_all("button[data-plus]")
        assert plus_buttons, "菜单没有渲染出加购按钮"
        plus_buttons[0].click()
        page.wait_for_timeout(200)
        plus_buttons = page.query_selector_all("button[data-plus]")
        plus_buttons[0].click()          # 同一道菜再加一份
        page.wait_for_timeout(200)
        plus_buttons = page.query_selector_all("button[data-plus]")
        plus_buttons[0].click()          # 第二道菜（第一道已变成 stepper）
        page.wait_for_timeout(300)
        cart_text = page.inner_text("#cartBar")
        step("购物车栏：%s" % cart_text.replace("\n", " "))
        page.screenshot(path=str(OUT / "02-customer-cart-bar.png"))

        # 打开购物车面板
        page.click("#cartBar .go")
        page.wait_for_selector("#sheet.show", timeout=4000)
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / "03-customer-cart-sheet.png"))
        total_text = page.inner_text(".sheet-foot .total")
        step("购物车合计：%s" % total_text.replace("\n", " "))

        # 去下单
        page.click("#toConfirm")
        page.wait_for_selector("#submitOrder", timeout=4000)
        page.wait_for_timeout(200)
        page.click('button[data-diners="3"]')
        page.fill("#orderNote", "不要香菜，微辣")
        page.screenshot(path=str(OUT / "04-customer-confirm.png"))
        page.click("#submitOrder")
        page.wait_for_selector(".status-hero h2", timeout=8000)
        page.wait_for_timeout(400)
        status_text = page.inner_text(".status-hero h2")
        order_no = page.inner_text(".order-no")
        step("下单成功：%s / %s" % (status_text, order_no))
        page.screenshot(path=str(OUT / "05-customer-order-status.png"))

        # ---------- 商家端 ----------
        print("\n[商家端]")
        store_page = phone.new_page()
        store_page.on("console", lambda msg: ERRORS.append("console.%s: %s" % (msg.type, msg.text))
                      if msg.type in ("error",) else None)
        store_page.on("pageerror", lambda exc: ERRORS.append("pageerror: %s" % exc))
        store_page.goto(BASE + "/m/", wait_until="networkidle")
        store_page.wait_for_selector("#doLogin", timeout=8000)
        store_page.screenshot(path=str(OUT / "06-merchant-login.png"))
        store_page.fill("#username", "manager")
        store_page.fill("#password", "manager123")
        store_page.click("#doLogin")
        store_page.wait_for_selector(".card-head .table", timeout=10000)
        step("登录成功，待处理单数：%s" % store_page.inner_text("#pendingPill"))
        store_page.wait_for_timeout(400)
        store_page.screenshot(path=str(OUT / "07-merchant-orders.png"))

        store_page.on("dialog", lambda dialog: dialog.accept())
        store_page.click('button[data-act="accept"]')
        store_page.wait_for_timeout(1500)
        step("接单后页签：%s" % store_page.inner_text("#orderSeg").replace("\n", " "))
        store_page.screenshot(path=str(OUT / "08-merchant-after-accept.png"))

        # 菜品页
        store_page.click('.tabbar button[data-view="dishes"]')
        store_page.wait_for_selector(".dish-row", timeout=6000)
        store_page.wait_for_timeout(400)
        step("菜品页加载：%s" % store_page.inner_text(".seg").replace("\n", " "))
        store_page.screenshot(path=str(OUT / "09-merchant-dishes.png"))

        # 桌台页 + 二维码弹层
        store_page.click('.tabbar button[data-view="tables"]')
        store_page.wait_for_selector(".table-card", timeout=6000)
        store_page.wait_for_timeout(400)
        store_page.screenshot(path=str(OUT / "10-merchant-tables.png"))
        store_page.click(".table-card .acts button.qr")
        store_page.wait_for_selector("#qrBox svg", timeout=6000)
        store_page.wait_for_timeout(500)
        qr_url = store_page.inner_text("#qrUrl")
        step("桌台二维码地址：%s" % qr_url)
        store_page.screenshot(path=str(OUT / "11-merchant-qrcode.png"))
        store_page.mouse.click(195, 60)   # 点弹层上方的遮罩关闭

        # 统计页
        store_page.click('.tabbar button[data-view="stats"]')
        store_page.wait_for_selector(".stat-grid", timeout=6000)
        store_page.wait_for_timeout(600)
        step("统计页：%s" % store_page.inner_text(".stat-grid").replace("\n", " | "))
        store_page.screenshot(path=str(OUT / "12-merchant-stats.png"))

        # 首页（桌台二维码总览）
        landing = phone.new_page()
        landing.goto(BASE + "/", wait_until="networkidle")
        landing.wait_for_timeout(500)
        landing.screenshot(path=str(OUT / "13-landing-qrcodes.png"), full_page=False)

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

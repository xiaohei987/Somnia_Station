"""Somnia Station 后端入口。

设计目标（对应总体 PRD Q5）：单进程、零外部服务、门店局域网可跑，
顾客手机扫码即可用；同一进程同时托管接口 + 顾客 H5 + 商家控制台。
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, qr
from .deps import client_base_url
from .errors import ApiError, E_PARAM, E_SERVER, fail_response, ok
from .routers import (
    auth, menu, merchant_menu, merchant_orders, merchant_stats, merchant_store, orders, service_calls, uploads,
)
from .seed import seed
from .serializers import table_dto
from .utils import now_iso

VERSION = "0.1.0"
SWEEP_INTERVAL = 60


class _AccessLogWithoutQuery(logging.Filter):
    """Legacy clients may use query credentials; never copy query strings to access logs."""

    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) == 5:
            args = list(record.args)
            if isinstance(args[2], str):
                args[2] = args[2].split("?", 1)[0]
                record.args = tuple(args)
        return True


logging.getLogger("uvicorn.access").addFilter(_AccessLogWithoutQuery())


def _sweeper():
    def loop():
        while True:
            try:
                domain_rows = db.query_all("SELECT DISTINCT store_id FROM orders WHERE status='pending_pay'")
                for row in domain_rows:
                    from . import domain

                    domain.sweep_pending_pay(row["store_id"])
            except Exception:
                pass
            threading.Event().wait(SWEEP_INTERVAL)

    thread = threading.Thread(target=loop, name="somnia-sweeper", daemon=True)
    thread.start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    config.token_secret()
    db.connect()
    result = seed()
    if result.get("seeded"):
        print("[init] 演示数据已写入：%s" % result)
    _sweeper()
    # 手机 App 局域网自动发现（UDP 8123）
    import os

    from . import discovery

    discovery.start(int(os.environ.get("SOMNIA_HTTP_PORT", config.PORT)))
    print("[init] Somnia Station backend %s 已启动" % VERSION)
    yield


app = FastAPI(
    title="Somnia Station API",
    version=VERSION,
    description="堂食扫码点餐系统后端：顾客端（桌台会话）+ 商家端（账号 JWT）",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    return fail_response(exc)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    detail = "; ".join(
        "%s: %s" % (".".join(str(p) for p in err.get("loc", [])[1:]), err.get("msg", "")) for err in exc.errors()
    )
    return fail_response(ApiError(E_PARAM, "参数校验失败（%s）" % (detail or "请检查请求体")))


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    import traceback

    traceback.print_exc()
    return JSONResponse(status_code=500, content={"code": E_SERVER, "message": "服务器内部错误", "data": None})


# ---------------- 业务路由 ----------------
API = "/api/v1"
for module in (auth, menu, orders, merchant_orders, merchant_menu, merchant_store, merchant_stats,
               service_calls, uploads):
    app.include_router(module.router, prefix=API)


@app.get(API + "/health", tags=["system"], summary="健康检查")
def health():
    return ok({"status": "up", "version": VERSION, "time": now_iso(),
               "db": str(config.DB_PATH.name), "paymentMode": "offline"})


@app.get(API + "/system/addresses", tags=["system"], summary="候选访问地址（手机扫码用哪个地址）")
def addresses(request: Request):
    from .netutil import lan_ipv4_list

    port = request.url.port or 80
    scheme = request.url.scheme or "http"
    candidates = ["%s://%s:%d" % (scheme, ip, port) for ip in lan_ipv4_list()]
    return ok({"current": client_base_url(request), "candidates": candidates,
               "hint": "手机与这台电脑连同一 Wi-Fi，选与电脑同网段的地址；扫码前先确认手机浏览器能打开该地址"})


# ---------------- 顾客端 H5 ----------------
CUSTOMER_INDEX = config.STATIC_DIR / "customer" / "index.html"
MERCHANT_INDEX = config.STATIC_DIR / "merchant" / "index.html"


@app.get("/t/{table_code}", include_in_schema=False)
def customer_app(table_code: str):
    return FileResponse(str(CUSTOMER_INDEX))


@app.get("/m/", include_in_schema=False)
@app.get("/m", include_in_schema=False)
def merchant_console():
    return FileResponse(str(MERCHANT_INDEX))


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    """Service Worker 必须从根路径提供，才能拦截 /m/ 与 /t/* 的导航请求。"""
    return FileResponse(str(config.STATIC_DIR / "sw.js"), media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


APK_FILE = config.STATIC_DIR / "download" / "SomniaStation-1.0.0.apk"


@app.get("/download/SomniaStation.apk", include_in_schema=False)
def download_apk():
    """手机端安装包（WebView 外壳 App）。"""
    return FileResponse(str(APK_FILE), media_type="application/vnd.android.package-archive",
                        filename="SomniaStation-1.0.0.apk")


@app.get("/", include_in_schema=False)
def landing(request: Request):
    """门店主机 / 电脑浏览器上打开：看所有桌台二维码，直接拿手机扫。"""
    from .netutil import lan_ipv4_list

    base = client_base_url(request)
    tips = ""
    if "127.0.0.1" in base or "localhost" in base:
        lan = ["http://%s:%s" % (ip, request.url.port or 8000) for ip in lan_ipv4_list()]
        if lan:
            base = lan[0]
            tips = ('<div class="tip">当前是电脑本机访问，二维码已按局域网地址 '
                    '<b>%s</b> 生成；手机连同一 Wi-Fi 扫描即可。'
                    '若打不开，换成：%s</div>') % (
                base, " ".join('<a href="/?base=%s">%s</a>' % (item.replace(":", "__"), item) for item in lan))
    else:
        lan = ["http://%s:%s" % (ip, request.url.port or 8000) for ip in lan_ipv4_list()]
        if lan:
            tips = '<div class="tip">手机需与电脑同网段，可用地址：%s</div>' % " ".join(
                '<a href="/?base=%s">%s</a>' % (item.replace(":", "__"), item) for item in lan)

    override = request.query_params.get("base")
    if override:
        base = override.replace("__", ":")

    rows = db.query_all("SELECT * FROM dining_tables WHERE enabled=1 ORDER BY sort, created_at")
    cards = []
    for row in rows:
        url = "%s/t/%s" % (base, row["table_code"])
        cards.append(
            '<div class="card"><div class="qr">%s</div><div class="tn">%s</div>'
            '<div class="code">%s</div><a class="open" href="%s">打开点餐页</a></div>'
            % (qr.render_svg(url, scale=5), row["name"], row["table_code"], url)
        )
    apk_url = base + "/download/SomniaStation.apk"
    console_url = base + "/m/"
    install_card = (
        '<div class="pwa">'
        '<div class="pwa-item"><div class="pwa-qr">%s</div>'
        '<b>手机装 App（APK）</b><span>扫码下载安装；装完自动发现门店电脑，也可手填 <code>%s</code></span>'
        '<a href="%s">直接下载</a></div>'
        '<div class="pwa-item"><div class="pwa-qr">%s</div>'
        '<b>或者免安装（PWA）</b><span>扫码打开工作台 → 安卓点「安装到桌面」/ iPhone 分享→添加到主屏幕</span>'
        '<a href="%s">打开工作台</a></div>'
        '</div>'
    ) % (qr.render_svg(apk_url, scale=5), base, apk_url, qr.render_svg(console_url, scale=5), console_url)
    store = db.query_one("SELECT * FROM stores ORDER BY created_at LIMIT 1")
    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Somnia Station · 桌台二维码</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f6f7f9;color:#1f2329}
header{padding:20px 16px;background:#fff;border-bottom:1px solid #eceef1}
h1{font-size:18px;margin:0 0 6px}p{margin:0;color:#6b7280;font-size:13px;line-height:1.7}
.tip{margin-top:10px;background:#fff4e5;color:#8a5a00;font-size:12.5px;padding:9px 11px;border-radius:10px;line-height:1.6}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:14px;padding:16px}
.card{background:#fff;border-radius:14px;padding:12px;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.06)}
.qr svg{width:100%%;height:auto;border-radius:8px}
.tn{font-weight:600;margin-top:8px;font-size:15px}.code{color:#9aa1aa;font-size:11px;margin:2px 0 8px}
.open{display:block;font-size:12px;color:#ff6b35;text-decoration:none}
footer{padding:14px 16px 40px;color:#9aa1aa;font-size:12px;line-height:1.9}
a{color:#ff6b35}
.pwa{display:flex;gap:12px;padding:16px 16px 0;flex-wrap:wrap}
.pwa-item{flex:1 1 260px;background:#fff;border-radius:14px;padding:12px;display:flex;gap:12px;align-items:flex-start;box-shadow:0 1px 3px rgba(0,0,0,.06)}
.pwa-qr{width:96px;flex:0 0 96px}.pwa-qr svg{width:96px;height:96px}
.pwa-item b{display:block;font-size:14px;margin-bottom:4px}
.pwa-item span{display:block;font-size:12px;color:#6b7280;line-height:1.6}
.pwa-item code{background:#f4f5f7;padding:1px 5px;border-radius:4px;font-size:11.5px}
.pwa-item a{font-size:12.5px;text-decoration:none;display:inline-block;margin-top:6px}
</style></head><body>
<header><h1>%s · 桌台二维码</h1>
<p>手机连同一 Wi-Fi，用相机扫下方任一二维码即可点餐；也可直接打开 <a href="/m/">商家工作台</a> 或 <a href="/api/docs">接口文档</a>。</p>
%s</header>
%s
<div class="grid">%s</div>
<footer>演示账号：店长 manager / manager123 ｜ 店员 staff / staff123<br>
顾客端地址形如 /t/&lt;tableCode&gt;；商家工作台 /m/；接口基址 /api/v1</footer>
</body></html>""" % (
        (store["name"] if store else "Somnia Station"), tips, install_card, "".join(cards) or "<p>暂无桌台</p>"
    )
    return HTMLResponse(html)


# ---------------- 静态资源 ----------------
config.ensure_dirs()
app.mount("/uploads", StaticFiles(directory=str(config.UPLOAD_DIR)), name="uploads")
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")

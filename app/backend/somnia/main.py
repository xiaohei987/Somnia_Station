"""Somnia Station 后端入口。

设计目标（对应总体 PRD Q5）：单进程、零外部服务、门店局域网可跑，
顾客手机扫码即可用；同一进程同时托管接口 + 顾客端 Flutter 构建 + 商家控制台。
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .deps import client_base_url
from .errors import ApiError, E_PARAM, E_SERVER, fail_response, ok
from .routers import (
    auth, menu, merchant_checkout, payment_listener, merchant_menu, merchant_orders, merchant_stats, merchant_store, tester_tools, orders, service_calls, uploads, app_update,
)
from .seed import deactivate_staff_accounts, seed, seed_tester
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


def _sweeper(stop_event: threading.Event):
    def loop():
        while not stop_event.is_set():
            try:
                domain_rows = db.query_all("SELECT DISTINCT store_id FROM orders WHERE status='pending_pay'")
                for row in domain_rows:
                    from . import domain

                    domain.sweep_pending_pay(row["store_id"])
            except Exception:
                pass
            if stop_event.wait(SWEEP_INTERVAL):
                break

    thread = threading.Thread(target=loop, name="somnia-sweeper", daemon=True)
    thread.start()
    return thread


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    config.token_secret()
    db.connect()
    from .checkout import recover_interrupted_creations
    recover_interrupted_creations()
    from . import payment_listener_inbox
    with db.write() as conn:
        conn.executescript(payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
        payment_listener_inbox.recover_interrupted(conn, now_iso())
    result = seed()
    tester_result = seed_tester()
    if tester_result.get("reason") == "test username or store ID already in use":
        logging.error("测试账号未创建：test 用户名或测试门店 ID 已被占用，请检查现有数据")
    if result.get("seeded"):
        print("[init] 演示数据已写入：%s" % result)
    unified = deactivate_staff_accounts()
    if unified["deactivated"]:
        logging.info("统一商家账号迁移：停用 %d 个遗留店员角色账号，撤销 %d 个登录会话", unified["deactivated"], unified["revokedSessions"])
    stop_event = threading.Event()
    sweeper = _sweeper(stop_event)
    # 手机 App 局域网自动发现（UDP 8123）；部署可信 HTTPS 前端时用 SOMNIA_HTTPS_PORT 告知 App
    import os

    from . import discovery

    try:
        https_port = int(os.environ.get("SOMNIA_HTTPS_PORT", "") or "0")
    except ValueError:
        https_port = 0
    try:
        discovery.start(int(os.environ.get("SOMNIA_HTTP_PORT", config.PORT)), https_port=https_port, stop_event=stop_event)
        print("[init] Somnia Station backend %s 已启动" % VERSION)
        yield
    finally:
        stop_event.set()
        sweeper.join(timeout=2)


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
for module in (auth, menu, orders, merchant_orders, merchant_checkout, payment_listener, merchant_menu, merchant_store, merchant_stats,
               service_calls, tester_tools, uploads, app_update):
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


# ---------------- 顾客端（Flutter Web 构建，ADR-0004 D1–D5） ----------------
# 扫码入口唯一：/t/{tableCode}（含子路径）统一返回 Flutter 构建的 index.html
# （SPA fallback）；构建产物由 scripts/sync_flutter_web.py 拷入 static/flutter/
# （跳过 flutter_service_worker.js，顾客端暂不启用 SW，见 D6）。构建缺失时
# 返回引导页而非白屏。main.dart.js / assets/ / canvaskit/ / images/ 等资产
# 从根路径同源提供，保持 <base href="/"> 与既有二维码契约不变。
FLUTTER_DIR = config.STATIC_DIR / "flutter"
MERCHANT_INDEX = config.STATIC_DIR / "merchant" / "index.html"

# index.html 从根路径引用的顶层文件（Flutter web 默认构建产物）。
FLUTTER_ROOT_FILES = ("main.dart.js", "flutter_bootstrap.js", "flutter.js",
                      "version.json", "manifest.json", "favicon.png")
# 产物中的目录前缀，从根路径提供。
FLUTTER_PREFIXES = ("assets", "canvaskit", "images", "icons")


def _flutter_guide_page() -> str:
    """构建缺失时的引导页（联调清单 A1：不白屏，提示构建与同步步骤）。"""
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>顾客端尚未构建</title>
<style>body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f6f7f9;color:#1f2329;margin:0;display:flex;min-height:100vh;align-items:center;justify-content:center}
.card{background:#fff;border-radius:16px;box-shadow:0 2px 8px rgba(0,0,0,.08);padding:28px;max-width:560px;line-height:1.8}
h1{font-size:20px;margin:0 0 10px}p{margin:6px 0;color:#4b5563;font-size:14px}
code{background:#f4f5f7;padding:2px 6px;border-radius:6px;font-size:13px}
ol{padding-left:22px;font-size:14px;color:#4b5563}
</style></head><body><div class="card">
<h1>顾客端页面尚未构建</h1>
<p>扫码入口已切换为顾客端 Flutter Web 构建（ADR-0004），但本机还没有构建产物或未同步到后端。请依次执行：</p>
<ol>
<li><code>cd web &amp;&amp; flutter build web</code></li>
<li><code>python app/backend/scripts/sync_flutter_web.py</code></li>
<li>重启后端后刷新本页</li>
</ol>
<p>构建并同步完成后，桌台二维码（<code>/t/&lt;tableCode&gt;</code>）即可直接进入点餐页。</p>
</div></body></html>"""


def _customer_entry():
    index = FLUTTER_DIR / "index.html"
    if not index.is_file():
        return HTMLResponse(_flutter_guide_page(), status_code=503)
    return FileResponse(str(index), headers={"Cache-Control": "no-cache, must-revalidate"})


def _flutter_file(name: str):
    target = (FLUTTER_DIR / name).resolve()
    if FLUTTER_DIR.resolve() not in target.parents and target != FLUTTER_DIR.resolve():
        return None
    if not target.is_file():
        return None
    return target


@app.get("/", include_in_schema=False)
def customer_scan_guide():
    """无桌台会话时由顾客端显示扫码引导，不公开门店桌台列表。"""
    return _customer_entry()


@app.get("/t/{table_code}", include_in_schema=False)
@app.get("/t/{table_code}/{rest:path}", include_in_schema=False)
def customer_app(table_code: str, rest: str = ""):
    """顾客端入口与深链子路径（详情 / 确认页 / 订单状态）统一回落应用入口。"""
    return _customer_entry()


def _register_flutter_assets(app: FastAPI, prefix: str):
    """把 Flutter 产物目录挂到根路径（ADR-0004 D3：根级资产路由）。"""

    @app.get("/%s/{rest:path}" % prefix, include_in_schema=False)
    def _flutter_asset(rest: str, _prefix: str = prefix):
        target = _flutter_file("%s/%s" % (_prefix, rest))
        if target is None:
            return HTMLResponse("Not Found", status_code=404)
        # /assets/、/canvaskit/ 路径带版本指纹可长缓存；images/icons 按 1 小时。
        cache = "public, max-age=604800, immutable" if _prefix in ("assets", "canvaskit") else "public, max-age=3600"
        return FileResponse(str(target), headers={"Cache-Control": cache})


for _prefix in FLUTTER_PREFIXES:
    _register_flutter_assets(app, _prefix)


def _register_flutter_root_files(app: FastAPI, name: str):
    @app.get("/" + name, include_in_schema=False)
    def _flutter_root_file(_name: str = name):
        target = _flutter_file(_name)
        if target is None:
            return HTMLResponse("Not Found", status_code=404)
        return FileResponse(str(target), headers={"Cache-Control": "no-cache"})


for _name in FLUTTER_ROOT_FILES:
    _register_flutter_root_files(app, _name)



@app.get("/m/", include_in_schema=False)
@app.get("/m", include_in_schema=False)
@app.get("/_workbench_v19/m/", include_in_schema=False)
def merchant_console():
    return FileResponse(str(MERCHANT_INDEX), headers={"Cache-Control": "no-cache, must-revalidate"})


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    """Service Worker 仅服务商家工作台（顾客端 Flutter 构建不启用 SW，ADR-0004 D6）。"""
    return FileResponse(str(config.STATIC_DIR / "sw.js"), media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


APK_FILE = config.STATIC_DIR / "download" / "SomniaStation-1.0.0.apk"


@app.get("/download/SomniaStation.apk", include_in_schema=False)
def download_apk():
    """手机端安装包（WebView 外壳 App）。"""
    return FileResponse(str(APK_FILE), media_type="application/vnd.android.package-archive",
                        filename="SomniaStation-1.0.0.apk")


# ---------------- 静态资源 ----------------
config.ensure_dirs()
app.mount("/uploads", StaticFiles(directory=str(config.UPLOAD_DIR)), name="uploads")
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")

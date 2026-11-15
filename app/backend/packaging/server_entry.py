"""冻结版（exe）服务端入口。

双击 `SomniaStation.exe` → 后台启动服务 → 自动打开浏览器。
    SomniaStation.exe                 启动（若已在运行则只打开浏览器）
    SomniaStation.exe --port 8080     指定端口
    SomniaStation.exe --no-browser    不打开浏览器（开机自启用）
    SomniaStation.exe --stop          停止正在运行的实例
"""
from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection
import webbrowser
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
EXE_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
if not FROZEN:
    # 开发态直接运行本文件时，把 backend/ 加入导入路径
    _BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
    if _BACKEND_DIR not in sys.path:
        sys.path.insert(0, _BACKEND_DIR)
if FROZEN:
    os.environ.setdefault("SOMNIA_STATIC_DIR", str(EXE_DIR / "static"))
    os.environ.setdefault("SOMNIA_DATA_DIR", str(EXE_DIR / "data"))

DATA_DIR = Path(os.environ.get("SOMNIA_DATA_DIR", str(EXE_DIR / "data")))
LOG_DIR = DATA_DIR / "logs"
PID_FILE = DATA_DIR / "server.pid"
PORT_FILE = DATA_DIR / "server.port"
VERSION = "0.1.0"


def _setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "server.log"
    if len(str(log_path)) and log_path.exists() and log_path.stat().st_size > 5 * 1024 * 1024:
        try:
            log_path.replace(LOG_DIR / "server.1.log")
        except OSError:
            pass
    stream = open(log_path, "a", buffering=1, encoding="utf-8", errors="replace")
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = stream
        sys.stderr = stream
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.StreamHandler(stream)],
    )


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def _our_instance(port: int) -> bool:
    if not (1 <= port <= 65535):
        return False
    # 目标固定为本机回环地址，port 为纯整数，不存在 SSRF 面
    conn = HTTPConnection("127.0.0.1", port, timeout=1.2)
    try:
        conn.request("GET", "/api/v1/health")
        response = conn.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        return payload.get("code") == 0
    except Exception:
        return False
    finally:
        conn.close()


def _open_browser(port: int) -> None:
    time.sleep(1.8)
    webbrowser.open("http://127.0.0.1:%d/m/" % port)


def _stop() -> int:
    if not PID_FILE.exists():
        _message("Somnia Station 当前没有在运行。")
        return 0
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip() or "0")
    except (ValueError, OSError):
        pid = 0
    if pid and 1 <= pid <= 4194304:
        # 列表参数不经 shell 解释，消除命令注入面（taskkill 仅在本机执行）
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except OSError:
            pass
    try:
        PID_FILE.unlink()
    except OSError:
        pass
    _message("Somnia Station 已停止。")
    return 0


def _message(text: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "Somnia Station", 0x40)
    except Exception:
        print(text)


def main() -> int:
    args = sys.argv[1:]
    if "--stop" in args:
        return _stop()

    requested = 8000
    if "--port" in args:
        try:
            requested = int(args[args.index("--port") + 1])
        except (IndexError, ValueError):
            requested = 8000
    requested = int(os.environ.get("SOMNIA_PORT", requested))
    if not (1 <= requested <= 65535):
        print("[init] 端口 %d 无效，改用默认 8000" % requested)
        requested = 8000

    _setup_logging()

    # 已在运行：直接打开浏览器，不重复起进程
    if _our_instance(requested):
        print("[init] 服务已在运行，直接打开浏览器")
        if "--no-browser" not in args:
            webbrowser.open("http://127.0.0.1:%d/m/" % requested)
        return 0

    port = requested
    for candidate in range(requested, requested + 12):
        if _port_free(candidate):
            port = candidate
            break

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["SOMNIA_HTTP_PORT"] = str(port)
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    PORT_FILE.write_text(str(port), encoding="utf-8")

    if port != requested:
        print("[init] 端口 %d 被占用，改用 %d" % (requested, port))

    from somnia.main import app

    import uvicorn

    if "--no-browser" not in args:
        threading.Thread(target=_open_browser, args=(port,), daemon=True).start()

    print("=" * 60)
    print(" Somnia Station %s · http://127.0.0.1:%d/" % (VERSION, port))
    print(" 数据目录：%s" % DATA_DIR)
    print(" 日志：%s" % (LOG_DIR / "server.log"))
    print("=" * 60)
    try:
        uvicorn.run(app, host="0.0.0.0", port=port, log_level="info", access_log=False)
    finally:
        try:
            PID_FILE.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

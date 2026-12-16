#!/usr/bin/env python
"""启动后端（含演示数据初始化）。

    python run.py                    # 0.0.0.0:8000，手机同 Wi-Fi 可访问
    python run.py --port 8080        # 换端口
    python run.py --reload           # 开发热重载
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from somnia.netutil import lan_ipv4_list  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Somnia Station backend")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    parser.add_argument("--certfile", default=None, help="TLS 证书（PEM）；与 --keyfile 同时提供时启用 HTTPS")
    parser.add_argument("--keyfile", default=None, help="TLS 私钥（PEM）")
    args = parser.parse_args()

    import os

    os.environ["SOMNIA_HTTP_PORT"] = str(args.port)

    import uvicorn

    tls = {}
    if args.certfile and args.keyfile:
        # 无域名部署用自签证书；商家 App 构建时烘焙证书指纹锁定，浏览器仍会提示不受信
        tls = {"ssl_certfile": args.certfile, "ssl_keyfile": args.keyfile}

    print("=" * 62)
    print(" Somnia Station · 堂食扫码点餐后端")
    print("=" * 62)
    scheme = "https" if tls else "http"
    print(" 电脑商家工作台：%s://127.0.0.1:%d/m/" % (scheme, args.port))
    for ip in lan_ipv4_list():
        print(" 手机商家工作台：%s://%s:%d/m/" % (scheme, ip, args.port))
    print(" 演示账号：      manager / manager123")
    print(" 顾客点餐页：    /t/<tableCode>                 （扫码直达）")
    print(" 接口文档：      /api/docs")
    print("=" * 62)
    uvicorn.run("somnia.main:app", host=args.host, port=args.port, reload=args.reload, log_level="info", **tls)


if __name__ == "__main__":
    main()

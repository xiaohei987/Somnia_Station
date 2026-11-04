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
    args = parser.parse_args()

    import os

    os.environ["SOMNIA_HTTP_PORT"] = str(args.port)

    import uvicorn

    print("=" * 62)
    print(" Somnia Station · 堂食扫码点餐后端")
    print("=" * 62)
    print(" 电脑本机：      http://127.0.0.1:%d/         （桌台二维码总览）" % args.port)
    for ip in lan_ipv4_list():
        print(" 手机同一 Wi-Fi：http://%s:%d/          ← 手机上打开这个" % (ip, args.port))
    print(" 商家工作台：    /m/                           （manager / manager123）")
    print(" 顾客点餐页：    /t/<tableCode>                 （扫码直达）")
    print(" 接口文档：      /api/docs")
    print("-" * 62)
    print(" 提示：二维码里的地址由手机访问时使用的 Host 决定，")
    print("      因此请先用手机打开上面「手机同一 Wi-Fi」的地址，再点桌台二维码。")
    print("=" * 62)
    uvicorn.run("somnia.main:app", host=args.host, port=args.port, reload=args.reload, log_level="info")


if __name__ == "__main__":
    main()

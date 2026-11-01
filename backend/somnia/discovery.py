"""局域网自动发现：手机 App 广播一个 UDP 包，后端回自己的 HTTP 地址。

用途：店员装完 App 不用手输 IP —— 只要手机和门店电脑同一 Wi-Fi，App 一问就知道该连哪。
    App  → UDP 广播 255.255.255.255:8123  "SOMNIA_STATION_DISCOVER"
    后端 → 单播回复 "SOMNIA_STATION:http://192.168.1.10:8000"
"""
from __future__ import annotations

import logging
import socket
import threading

MAGIC_PREFIX = b"SOMNIA_STATION_DISCOVER"
REPLY_PREFIX = "SOMNIA_STATION:http://"
DISCOVERY_PORT = 8123

logger = logging.getLogger("somnia.discovery")


def _local_ip_towards(peer_ip: str) -> str:
    """用「到对端的路由」选出本机应该报哪个网卡的地址。"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((peer_ip, 9))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def start(http_port: int, udp_port: int = DISCOVERY_PORT) -> bool:
    """启动监听线程；端口被占用时安静退出（不影响主服务）。"""

    def loop() -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", udp_port))
        except OSError as error:
            logger.info("自动发现未启用（UDP %d 不可用：%s）", udp_port, error)
            return
        logger.info("自动发现已启用：UDP %d", udp_port)
        while True:
            try:
                data, addr = sock.recvfrom(512)
            except OSError:
                continue
            if not data.startswith(MAGIC_PREFIX[:8]):
                continue
            ip = _local_ip_towards(addr[0])
            reply = ("%s%s:%d" % (REPLY_PREFIX, ip, http_port)).encode("utf-8")
            try:
                sock.sendto(reply, addr)
            except OSError:
                pass

    thread = threading.Thread(target=loop, name="somnia-discovery", daemon=True)
    thread.start()
    return True

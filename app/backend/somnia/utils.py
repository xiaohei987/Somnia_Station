"""时间 / ID / 金额工具。全链路：时间为 ISO 8601 UTC，金额为整数分。"""
from __future__ import annotations

import random
import string
from datetime import datetime, timedelta, timezone

from . import config

TZ = timezone(timedelta(minutes=config.TZ_OFFSET_MINUTES))


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    """统一输出 UTC ISO 8601，如 2026-11-01T12:30:00Z"""
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_iso() -> str:
    return iso(utcnow())


def parse_iso(value: str):
    if not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def local_now() -> datetime:
    """门店本地时间（默认 UTC+8），用于营业时间与「今日」统计。"""
    return utcnow().astimezone(TZ)


def today_local_str() -> str:
    return local_now().strftime("%Y-%m-%d")


def local_date_of(iso_text: str) -> str:
    dt = parse_iso(iso_text)
    if not dt:
        return ""
    return dt.astimezone(TZ).strftime("%Y-%m-%d")


def day_range_utc(day: str):
    """把本地日期（YYYY-MM-DD）转成 UTC 起止时间，用于订单筛选。"""
    start_local = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=TZ)
    end_local = start_local + timedelta(days=1)
    return iso(start_local.astimezone(timezone.utc)), iso(end_local.astimezone(timezone.utc))


def recent_days_start_utc(days: int = 2) -> str:
    """近 N 个本地自然日（含今天）的共同起点：前 N-1 天 00:00 本地时间的 UTC 表示。

    复用 day_range_utc 切日，口径与营业统计一致；用于订单列表/角标「近两天」过滤。
    """
    start_local = local_now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    return day_range_utc(start_local.strftime("%Y-%m-%d"))[0]


_RAND = random.SystemRandom()
_ALPHABET = string.ascii_lowercase + string.digits


def short_id(prefix: str, length: int = 6) -> str:
    return prefix + "".join(_RAND.choice(_ALPHABET) for _ in range(length))


def money_yuan(cents: int) -> str:
    return "%.2f" % (cents / 100.0)


def parse_money(value) -> int:
    """接受 12.5 / "12.50" / 1250(分, 仅整数 int) → 分。前端统一传分更稳，此处兼容元。"""
    if isinstance(value, bool):
        raise ValueError("金额非法")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value * 100))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("金额不能为空")
        return int(round(float(text) * 100))
    raise ValueError("金额非法")


def is_store_open(open_time: str, close_time: str, moment: datetime = None) -> bool:
    """支持跨零点营业（如 17:00–02:00）。"""
    moment = moment or local_now()
    current = moment.hour * 60 + moment.minute
    try:
        oh, om = [int(x) for x in open_time.split(":")]
        ch, cm = [int(x) for x in close_time.split(":")]
    except (ValueError, AttributeError):
        return True
    start, end = oh * 60 + om, ch * 60 + cm
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end

"""商家端营业统计（统一商家账号，FR-M14 / US-M007）。"""
from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query

from .. import domain
from ..deps import require_merchant
from ..errors import ApiError, E_PARAM, ok
from ..utils import local_now, today_local_str

router = APIRouter()


def _date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError:
        raise ApiError(E_PARAM, "日期格式应为 YYYY-MM-DD")


@router.get("/merchant/stats/summary", summary="今日概览：营收 / 单量 / 客单价 / 完成与取消")
def summary(date: Optional[str] = Query(default=None, description="YYYY-MM-DD，默认今天"), staff=Depends(require_merchant)):
    if date is not None:
        _date(date)
    return ok(domain.stats_summary(staff["store_id"], date or today_local_str()))


@router.get("/merchant/stats/dishes/top", summary="菜品销量 TOP（今日 / 近 7 天 / 近 30 天）")
def top_dishes(range: str = Query(default="today", pattern="^(today|7d|30d)$"),
               limit: int = Query(default=10, ge=1, le=50), staff=Depends(require_merchant)):
    return ok(domain.stats_top_dishes(staff["store_id"], range, limit))


@router.get("/merchant/stats/revenue", summary="按日期范围的营收与订单数趋势")
def revenue(from_: Optional[str] = Query(default=None, alias="from"),
            to: Optional[str] = Query(default=None), staff=Depends(require_merchant)):
    today = today_local_str()
    date_to = to or today
    if from_:
        date_from = from_
    else:
        from datetime import timedelta

        date_from = (local_now() - timedelta(days=6)).strftime("%Y-%m-%d")
    if _date(date_from) > _date(date_to):
        raise ApiError(E_PARAM, "开始日期不能晚于结束日期")
    return ok(domain.stats_revenue(staff["store_id"], date_from, date_to))

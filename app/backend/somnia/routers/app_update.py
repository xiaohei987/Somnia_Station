"""官方商家 App 更新信息（公开只读，F-M015）。"""
from __future__ import annotations

from fastapi import APIRouter, Query

from .. import update_service
from ..errors import ok

router = APIRouter(tags=["app-update"])


@router.get("/app/update", summary="商家 App 最新版本")
def app_update(channel: str = Query("stable", description="stable 或 beta")):
    return ok(update_service.get_update(channel))

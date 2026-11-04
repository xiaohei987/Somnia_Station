"""菜品图片上传：直接 PUT/POST 原始二进制（免 multipart 依赖），落本地 data/uploads 并静态托管。

用法：
  curl -X POST "http://HOST:8000/api/v1/merchant/uploads?filename=fish.jpg" \
       -H "Authorization: Bearer TOKEN" -H "Content-Type: image/jpeg" --data-binary @fish.jpg
响应：{ "code":0, "data": { "url": "http://HOST:8000/uploads/xxxx.jpg", "path": "/uploads/xxxx.jpg" } }
"""
from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request

from .. import config
from ..deps import client_base_url, require_merchant
from ..errors import ApiError, E_PARAM, ok

router = APIRouter()

ALLOWED = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


@router.post("/merchant/uploads", summary="上传菜品图片（原始 body）")
async def upload(request: Request, filename: Optional[str] = Query(default=None), staff=Depends(require_merchant)):
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    ext = ALLOWED.get(content_type)
    if not ext:
        raise ApiError(E_PARAM, "仅支持 jpg / png / webp / gif 图片")
    body = await request.body()
    if not body:
        raise ApiError(E_PARAM, "上传内容为空")
    if len(body) > config.UPLOAD_MAX_BYTES:
        raise ApiError(E_PARAM, "图片超过 %d MB" % (config.UPLOAD_MAX_BYTES // (1024 * 1024)))

    import secrets

    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "", (filename or "img"))[:40]
    unique = secrets.token_hex(8) + ext
    config.ensure_dirs()
    target = config.UPLOAD_DIR / unique
    target.write_bytes(body)
    path = "/uploads/" + unique
    return ok({"url": client_base_url(request) + path, "path": path, "size": len(body),
               "originalName": safe_name, "uploadedBy": staff["id"]})

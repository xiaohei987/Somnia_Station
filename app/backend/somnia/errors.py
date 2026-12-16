"""统一响应结构与错误码（对应接口草案 §1、§6）。"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi.responses import JSONResponse

# ---- 错误码表：正式版，草案中的 401x/403x/404x 骨架在此拍实 ----
E_OK = 0
E_PARAM = 4000            # 参数错误（缺字段、格式非法）
E_AUTH = 4010             # 未认证 / token 无效
E_SESSION_EXPIRED = 4011  # 桌台会话过期或已失效
E_FORBIDDEN = 4030        # 无权限（如测试工具越权、测试门店禁止真实收款）
E_NOT_FOUND = 4040        # 资源不存在
E_TABLE_INVALID = 4041    # 桌台码无效
E_DISH_SOLDOUT = 1001     # 菜品已售罄 / 已下架
E_STORE_CLOSED = 1002     # 门店未营业
E_TABLE_DISABLED = 1003   # 桌台已停用
E_TABLE_DUP = 1004        # 桌号已存在
E_SPEC_INVALID = 1005     # 所选规格失效
E_STATUS_CONFLICT = 1006  # 订单状态不允许该操作
E_COOLDOWN = 1007         # 操作过于频繁（呼叫服务冷却）
E_PRICE_CHANGED = 1008    # 顾客确认价格与当前价格不一致
E_SERVER = 5000           # 服务器内部错误
E_UPSTREAM = 5020         # 更新服务上游（Gitee）不可用或响应不合法

HTTP_STATUS = {
    E_PARAM: 400,
    E_AUTH: 401,
    E_SESSION_EXPIRED: 401,
    E_FORBIDDEN: 403,
    E_NOT_FOUND: 404,
    E_TABLE_INVALID: 404,
    E_DISH_SOLDOUT: 409,
    E_STORE_CLOSED: 409,
    E_TABLE_DISABLED: 409,
    E_TABLE_DUP: 409,
    E_SPEC_INVALID: 409,
    E_STATUS_CONFLICT: 409,
    E_COOLDOWN: 429,
    E_PRICE_CHANGED: 409,
    E_SERVER: 500,
    E_UPSTREAM: 503,
}


class ApiError(Exception):
    def __init__(self, code: int, message: str, data: Optional[Any] = None, http_status: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data
        self.http_status = http_status or HTTP_STATUS.get(code, 400)


def ok(data: Any = None) -> Dict[str, Any]:
    return {"code": E_OK, "message": "ok", "data": data}


def fail_response(err: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=err.http_status,
        content={"code": err.code, "message": err.message, "data": err.data},
    )

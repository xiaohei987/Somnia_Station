"""请求体模型（pydantic v2）。金额单位一律为「分」。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class Body(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


# ---------- 会话 / 登录 ----------
class SessionCreate(Body):
    tableCode: str = Field(min_length=1, max_length=64)
    deviceInfo: Optional[Dict[str, Any]] = None
    previousToken: Optional[str] = Field(default=None, min_length=1, max_length=128)


class MerchantLogin(Body):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


# ---------- 订单 ----------
class OrderItemIn(Body):
    dishId: str = Field(min_length=1, max_length=64)
    skuId: Optional[str] = Field(default=None, min_length=1, max_length=128)
    quantity: int = Field(ge=1, le=99)
    confirmedPrice: Optional[int] = Field(default=None, ge=0, le=10000000)
    note: Optional[str] = Field(default="", max_length=200)


class OrderCreate(Body):
    items: List[OrderItemIn]
    diningType: str = Field(default="dine_in", pattern="^(dine_in|takeaway)$")
    diners: int = Field(default=1, ge=1, le=99)
    note: Optional[str] = Field(default="", max_length=200)
    clientOrderNo: Optional[str] = Field(default="", max_length=64)


class RejectBody(Body):
    reason: str = Field(default="", max_length=100)


# ---------- 菜品 / 分类 ----------
class SpecOption(Body):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=60)
    priceDelta: int = Field(default=0, ge=-10000000, le=10000000)


class SpecGroup(Body):
    groupId: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=60)
    required: bool = True
    options: List[SpecOption] = Field(min_length=1, max_length=50)


class SkuConfig(Body):
    skuId: str = Field(min_length=1, max_length=128)
    optionIds: List[str] = Field(max_length=20)


class DishCreate(Body):
    name: str = Field(min_length=1, max_length=60)
    price: int = Field(ge=0, le=10000000, description="单价，单位：分")
    categoryId: str = Field(min_length=1, max_length=64)
    image: Optional[str] = Field(default="", max_length=500)
    description: Optional[str] = Field(default="", max_length=500)
    status: Optional[str] = Field(default="on", pattern="^(on|off|soldout)$")
    sort: Optional[int] = Field(default=0, ge=0, le=9999)
    specs: Optional[List[SpecGroup]] = Field(default=None, max_length=20)
    skus: Optional[List[SkuConfig]] = Field(default=None, max_length=500)


class DishUpdate(Body):
    name: Optional[str] = Field(default=None, max_length=60)
    price: Optional[int] = Field(default=None, ge=0, le=10000000)
    categoryId: Optional[str] = Field(default=None, max_length=64)
    image: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=500)
    sort: Optional[int] = Field(default=None, ge=0, le=9999)
    specs: Optional[List[SpecGroup]] = Field(default=None, max_length=20)
    skus: Optional[List[SkuConfig]] = Field(default=None, max_length=500)


class DishStatus(Body):
    status: str = Field(pattern="^(on|off|soldout)$")


class DishBatchDelete(Body):
    ids: List[str] = Field(min_length=1, max_length=100, description="1～100 条，服务端去重")


class DishBatchStatus(Body):
    ids: List[str] = Field(min_length=1, max_length=100, description="1～100 条，服务端去重")
    status: str = Field(pattern="^(on|off|soldout)$")


class CategoryCreate(Body):
    name: str = Field(min_length=1, max_length=30)
    sort: Optional[int] = Field(default=0, ge=0, le=999)


class CategoryUpdate(Body):
    name: Optional[str] = Field(default=None, max_length=30)
    sort: Optional[int] = Field(default=None, ge=0, le=999)
    enabled: Optional[bool] = None


# ---------- 桌台 / 门店 ----------
class TableCreate(Body):
    name: str = Field(min_length=1, max_length=30)
    seats: Optional[int] = Field(default=4, ge=1, le=50)
    sort: Optional[int] = Field(default=0, ge=0, le=999)
    tableCode: Optional[str] = Field(default="", max_length=64)


class TableUpdate(Body):
    name: Optional[str] = Field(default=None, max_length=30)
    seats: Optional[int] = Field(default=None, ge=1, le=50)
    sort: Optional[int] = Field(default=None, ge=0, le=999)
    enabled: Optional[bool] = None
    status: Optional[str] = Field(default=None, pattern="^(free|dining)$")


class StoreUpdate(Body):
    open: Optional[bool] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    announcement: Optional[str] = Field(default=None, max_length=200)
    openTime: Optional[str] = Field(default=None, pattern="^([01]\\d|2[0-3]):[0-5]\\d$")
    closeTime: Optional[str] = Field(default=None, pattern="^([01]\\d|2[0-3]):[0-5]\\d$")
    themeColor: Optional[str] = Field(default=None, max_length=20)
    defaultDiners: Optional[int] = Field(default=None, ge=1, le=20)
    paymentMode: Optional[str] = Field(default=None, pattern="^(offline|online|vmq)$")
    phone: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=200)


# ---------- 呼叫服务 ----------
class ServiceCallCreate(Body):
    kind: Optional[str] = Field(default="service", pattern="^(service|bill|water)$")
    note: Optional[str] = Field(default="", max_length=100)

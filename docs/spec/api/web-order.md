# 订单

> 来源：[接口草案 §3.4 / §4.1 / §5](../../prd/prd-api-draft.md)。顾客端订单能力为**下单 + 查看状态**两个接口；接单 / 拒单 / 完成等流转接口属商家端（`/merchant/orders`），见接口草案，不在本文档范围。
>
> 订单状态机（接口草案 §5）：`pending_pay → pending_accept → cooking → completed`，取消路径至 `cancelled`（终态）。**MVP（v1 线下收款）简化：下单直接进入 `pending_accept`**，`pending_pay` 暂不启用（总体 PRD Q1），M2 在线支付上线后恢复完整状态机。
>
> 用餐方式（PRD v0.2）：`diningType` 区分 `dine_in` 堂食 / `takeaway` 打包自取；**打包自取为 M2 能力**（F-W015），MVP 仅支持堂食。多规格菜品按「菜品 + 规格组合」（`skuId`）下单与计价（F-W014）。

## 接口：顾客下单

| 方法 | POST | 路径 | /api/v1/orders | 鉴权 | 顾客（tableToken） | 状态 | 已实现（后端已落地并联调核销 2026-11-06） |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

顾客提交订单。桌台由 `tableToken` 自动绑定，无需显式传桌台；多规格菜品传 `skuId`（来自[菜单接口](web-menu.md) `skus`），客户端提交已确认规格单价，服务端在写事务中核对价格并计算金额；变价须重新确认。对应功能文档 [F-W008 提交订单](../features/web/f-w008-order-submit.md)、[F-W014 规格选择](../features/web/f-w014-dish-specs.md)。

调用时机：下单确认页点击「提交订单」；就餐中加菜为再次调用本接口（生成独立新订单，F-W010）。

### 请求

Body（JSON）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| items | array | 是 | 菜品明细 |
| items[].dishId | string | 是 | 菜品 ID（来自菜单接口） |
| items[].skuId | string | 视菜品而定 | 销售单元 ID（「菜品 + 规格组合」）：**多规格菜品必传**（来自菜单接口 `skus`）；无规格菜品可省略，服务端回退默认 SKU |
| items[].quantity | integer | 是 | 数量，≥ 1 |
| items[].confirmedPrice | integer | 是 | 已确认的规格单价，整数分 |
| clientOrderNo | string | 建议 | 幂等键，网络失败时原键重试；明确拒绝后新建 |
| diningType | string | 否 | 用餐方式：`dine_in` 堂食（默认）/ `takeaway` 打包自取（**M2**，F-W015）；MVP 仅支持 `dine_in` |
| diners | integer | 否 | 就餐人数，1–99，默认 1；**打包自取单不传**（不要求人数） |
| note | string | 否 | 整单备注，自由文本，≤ 200 字；口味类偏好（如辣度）应通过规格表达，`note` 仅承接规格无法覆盖的备注（PRD W-Q1） |

```json
{
  "diningType": "dine_in",
  "items": [
    { "dishId": "d3001", "skuId": "d3001-mid", "quantity": 2, "confirmedPrice": 500 },
    { "dishId": "d3004", "skuId": "d3004-bland", "quantity": 1, "confirmedPrice": 400 }
  ],
  "diners": 3,
  "note": "不要香菜"
}
```

### 响应

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| orderId | string | 订单 ID（字符串型，生成策略后端定） |
| status | string | MVP 下为 `pending_accept`（待接单） |
| diningType | string | 用餐方式：`dine_in` / `takeaway`（M2） |
| table.id / table.name | string | 绑定桌台（**打包自取单无此字段**，改为返回 `pickupNo`） |
| pickupNo | string | 取餐号（形如 `P-17`），**仅打包自取单（M2）返回**，服务端生成 |
| amount.total | integer | 合计金额，**整数（分）**，服务端按规格单价计算 |
| items[].dishId / name / price / quantity | - | 菜品明细（price 为成交时**规格实际单价**，分） |
| items[].skuId | string | 销售单元 ID（无规格菜品省略） |
| items[].specs | array | 所选规格名列表（如 `["中辣", "大份"]`，供展示；无规格菜品省略） |
| createdAt | string | 下单时间，ISO 8601 UTC |

```json
{
  "orderId": "o20261101001",
  "status": "pending_accept",
  "diningType": "dine_in",
  "table": { "id": "t03", "name": "3号桌" },
  "amount": { "total": 1400 },
  "items": [
    { "dishId": "d3001", "skuId": "d3001-mid", "name": "香菜牛肉", "specs": ["微辣"], "price": 500, "quantity": 2 },
    { "dishId": "d3004", "skuId": "d3004-bland", "name": "肥牛", "specs": ["不辣"], "price": 400, "quantity": 1 }
  ],
  "createdAt": "2026-11-01T12:30:00Z"
}
```

> 多规格时 `price` 为按差价计算后的实际单价（演示集辣度为零差价，单价 = 基准价）。打包自取单（M2）为 `"diningType": "takeaway"`，无 `table` 字段，改为返回 `"pickupNo": "P-17"`。

失败示例（菜品售罄）：

```json
{ "code": 1001, "message": "菜品「干鱿鱼」已售罄", "data": null }
```

### 错误码

| code | 场景 |
| --- | --- |
| 401x | 会话失效（客户端自动重建会话后重试一次，见 ADR-0003） |
| 1001 | 菜品已售罄，下单失败（message 指明菜品名） |
| 1002 | 门店未营业，下单失败 |
| 1003 | 桌台已停用 |
| 1005 | 所选规格已失效或被调整，下单失败（客户端提示并引导重新选择规格，见 F-W014） |
| 1008 | 价格发生变化或未提供确认价，重新同步并确认后使用新幂等键 |
| 500x | 服务器内部错误 |

> 已确认并实现：幂等由客户端生成 `clientOrderNo`（同会话内唯一）保证，重复提交返回原订单 `code=0`（见 [backend-orders.md](backend-orders.md) §幂等）；弱网重试必传（F-W008）。

---

## 接口：订单详情（状态轮询）

| 方法 | GET | 路径 | /api/v1/orders/{id} | 鉴权 | 顾客（tableToken） | 状态 | 已实现（后端已落地并联调核销 2026-11-06） |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

获取单个订单详情，**顾客端轮询订单状态专用**（F-W009）。轮询策略见 [ADR-0002](../../adr/web-0002-order-status-refresh.md)：间隔建议 5s（可配置 5–10s），页面不可见暂停、终态（`completed` / `cancelled`）停止。

### 请求

路径参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | string | 是 | 订单 ID（下单响应返回的 orderId） |

### 响应

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| orderId | string | 订单 ID |
| status | string | 订单状态枚举（见下「状态枚举」） |
| rejectReason | string | 拒单原因，仅 `cancelled` 且因拒单取消时返回 |
| diningType | string | 用餐方式：`dine_in` / `takeaway`（M2） |
| table.id / table.name | string | 桌台（**打包自取单无此字段**） |
| pickupNo | string | 取餐号（形如 `P-17`），仅打包自取单（M2）返回，供状态页醒目展示（F-W015） |
| amount.total | integer | 合计金额（分） |
| items | array | 菜品明细（同下单响应：含 `skuId` 与 `specs` 规格名，price 为规格实际单价） |
| createdAt | string | 下单时间 |
| updatedAt | string | 最后状态变更时间（后端已返回，联调核销 2026-11-06） |

```json
{
  "orderId": "o20261101001",
  "status": "cooking",
  "diningType": "dine_in",
  "table": { "id": "t03", "name": "3号桌" },
  "amount": { "total": 1000 },
  "items": [
    { "dishId": "d3001", "skuId": "d3001-mid", "name": "香菜牛肉", "specs": ["微辣"], "price": 500, "quantity": 2 }
  ],
  "createdAt": "2026-11-01T12:30:00Z",
  "updatedAt": "2026-11-01T12:32:10Z"
}
```

### 状态枚举（接口草案 §5）

| 状态值 | 含义 | MVP 是否出现 |
| --- | --- | --- |
| pending_pay | 待支付 | 否（M2 在线支付启用） |
| pending_accept | 待接单 | 是（MVP 下单初始态） |
| cooking | 制作中 | 是 |
| completed | 已完成 | 是（终态） |
| cancelled | 已取消 | 是（终态，含拒单原因） |

### 错误码

| code | 场景 |
| --- | --- |
| 401x | 会话失效（重建会话后继续轮询） |
| 404x | 订单不存在 |
| 403x | 订单不属于当前桌台会话（异常场景，按通用错误提示） |
| 500x | 服务器内部错误 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 依据接口草案 v0.1 拆分为顾客侧正式接口文档（草案状态）；下单响应 status 按 MVP 简化记为 pending_accept | ZCode（AI 代拟，待评审） |
| 2026-11-01 | 同步 PRD v0.2：下单请求新增 `items[].skuId`（多规格必传）与 `diningType`（打包自取 M2）、`note` 承接口径调整；下单 / 详情响应新增 `diningType`、`items[].skuId` / `items[].specs`（规格实际单价）与 `pickupNo`（仅打包单）；新增错误码 1005（规格失效） | F-W014 / F-W015 拆解 | ZCode（AI 代拟，待评审） |

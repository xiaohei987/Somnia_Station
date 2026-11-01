# 订单

> 来源：[接口草案 §3.4 / §4.1 / §5](../../../../docs/prd/prd-api-draft.md)。顾客端订单能力为**下单 + 查看状态**两个接口；接单 / 拒单 / 完成等流转接口属商家端（`/merchant/orders`），见接口草案，不在本文档范围。
>
> 订单状态机（接口草案 §5）：`pending_pay → pending_accept → cooking → completed`，取消路径至 `cancelled`（终态）。**MVP（v1 线下收款）简化：下单直接进入 `pending_accept`**，`pending_pay` 暂不启用（总体 PRD Q1），M2 在线支付上线后恢复完整状态机。

## 接口：顾客下单

| 方法 | POST | 路径 | /api/v1/orders | 鉴权 | 顾客（tableToken） | 状态 | 草案 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

顾客提交订单。桌台由 `tableToken` 自动绑定，无需显式传桌台；单价与金额以**服务端计算为准**（客户端展示值仅作确认参考）。对应功能文档 [F-W008 提交订单](../features/f-w008-order-submit.md)。

调用时机：下单确认页点击「提交订单」；就餐中加菜为再次调用本接口（生成独立新订单，F-W010）。

### 请求

Body（JSON）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| items | array | 是 | 菜品明细 |
| items[].dishId | string | 是 | 菜品 ID（来自菜单接口） |
| items[].quantity | integer | 是 | 数量，≥ 1 |
| diners | integer | 否 | 就餐人数，1–99，默认 1 |
| note | string | 否 | 整单备注，自由文本，≤ 200 字 |

```json
{
  "items": [
    { "dishId": "d1001", "quantity": 2 },
    { "dishId": "d1003", "quantity": 1 }
  ],
  "diners": 3,
  "note": "不要香菜，微辣"
}
```

### 响应

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| orderId | string | 订单 ID（字符串型，生成策略后端定） |
| status | string | MVP 下为 `pending_accept`（待接单） |
| table.id / table.name | string | 绑定桌台 |
| amount.total | integer | 合计金额，**整数（分）**，服务端计算 |
| items[].dishId / name / price / quantity | - | 菜品明细（price 为成交时单价，分） |
| createdAt | string | 下单时间，ISO 8601 UTC |

```json
{
  "orderId": "o20261101001",
  "status": "pending_accept",
  "table": { "id": "t03", "name": "3号桌" },
  "amount": { "total": 15600 },
  "items": [
    { "dishId": "d1001", "name": "水煮鱼", "price": 5800, "quantity": 2 }
  ],
  "createdAt": "2026-11-01T12:30:00Z"
}
```

失败示例（菜品售罄）：

```json
{ "code": 1001, "message": "菜品「酸梅汤」已售罄", "data": null }
```

### 错误码

| code | 场景 |
| --- | --- |
| 401x | 会话失效（客户端自动重建会话后重试一次，见 ADR-0003） |
| 1001 | 菜品已售罄，下单失败（message 指明菜品名） |
| 1002 | 门店未营业，下单失败 |
| 1003 | 桌台已停用 |
| 500x | 服务器内部错误 |

> 待评审确认：下单接口的**幂等性**约定（重复提交 / 超时重试不产生重复订单），建议后端支持客户端生成的请求标识或提供订单查询兜底（见 F-W008 重试边界）。

---

## 接口：订单详情（状态轮询）

| 方法 | GET | 路径 | /api/v1/orders/{id} | 鉴权 | 顾客（tableToken） | 状态 | 草案 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

获取单个订单详情，**顾客端轮询订单状态专用**（F-W009）。轮询策略见 [ADR-0002](../../adr/0002-order-status-refresh.md)：间隔建议 5s（可配置 5–10s），页面不可见暂停、终态（`completed` / `cancelled`）停止。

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
| table.id / table.name | string | 桌台 |
| amount.total | integer | 合计金额（分） |
| items | array | 菜品明细（同下单响应） |
| createdAt | string | 下单时间 |
| updatedAt | string | 最后状态变更时间（**建议字段**，留痕用，待评审确认） |

```json
{
  "orderId": "o20261101001",
  "status": "cooking",
  "table": { "id": "t03", "name": "3号桌" },
  "amount": { "total": 15600 },
  "items": [
    { "dishId": "d1001", "name": "水煮鱼", "price": 5800, "quantity": 2 }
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

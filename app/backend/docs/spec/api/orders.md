# 订单（顾客下单 + 商家流转）

上游：顾客端 US-W005~W008 / FR-W07~W10；商家端 US-M002~M003 / FR-M03~M06；接口草案 §3.4、§4、§5。

## 接口：顾客下单

| 方法 | POST | 路径 | /api/v1/orders | 鉴权 | 顾客（桌台会话） | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述
提交购物车 → 服务端**重新计算金额**（不信任前端）→ 校验门店营业中、桌台可用、菜品可点 → 落库、写状态日志、产 `order.created` 事件、累加 `monthly_sales`、把桌台置为「就餐中」。
线下收款模式（`paymentMode=offline`）下订单直接进入 `pending_accept`；在线支付模式进入 `pending_pay`。

### 请求

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| items[].dishId | string | 是 | 菜品 ID |
| items[].quantity | number | 是 | 1~99，服务端会合并同菜品 |
| items[].note | string | 否 | 单菜备注（≤200 字） |
| diners | number | 否 | 就餐人数 1~50，默认 1 |
| note | string | 否 | 整单备注（≤300 字） |
| clientOrderNo | string | 否 | 客户端幂等键（同会话内唯一），弱网重试必传 |

```json
{
  "items": [{ "dishId": "d1001", "quantity": 2 }, { "dishId": "d1003", "quantity": 1 }],
  "diners": 3,
  "note": "不要香菜，微辣",
  "clientOrderNo": "c1761900000123"
}
```

### 响应 `data`（订单对象）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| orderId | string | 订单 ID |
| no | string | 订单号（`o` + 日期 + 序号），打印/对客展示用 |
| status | string | 见状态机 |
| table | object | `{ id, name }` |
| tableId / tableSessionId | string | 桌台与桌台会话 ID |
| diners | number | 就餐人数 |
| note | string | 整单备注 |
| amount.total | number | 合计（分），服务端计算 |
| amount.itemCount | number | 总件数 |
| items[] | array | `{ dishId, name, price, quantity, subtotal, note }` |
| rejectReason | string | 拒单原因（仅 `cancelled` 有值） |
| createdAt / paidAt / acceptedAt / completedAt / cancelledAt / updatedAt | string | ISO8601 UTC，未发生为 `null` |
| timeline[] | array | `{ from, to, operator, reason, at }` 状态轨迹（下单/详情接口返回） |

### 错误码

| code | 场景 |
| --- | --- |
| 4010 / 4011 | 未带或失效的桌台会话（前端应重新扫码建会话） |
| 4000 | 购物车为空、数量越界、缺 dishId |
| 1001 | 菜品售罄 / 已下架（消息带菜名） |
| 1002 | 门店未营业（消息带营业时间） |
| 1003 | 桌台已停用 |
| 4040 | 菜品不存在 |

### 幂等
同一 `tableSessionId + clientOrderNo` 重复提交 → 直接返回**原订单**（`code=0`），不产生第二单。前端提交按钮点击后即生成 `clientOrderNo`，网络超时重试安全。

## 接口：顾客订单列表 / 详情

| 方法 | GET | 路径 | /api/v1/orders · /api/v1/orders/{orderId} | 鉴权 | 顾客 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

- `GET /orders`：本会话订单列表，支持 `?status=` 过滤；用于「加菜」后展示本桌所有单。
- `GET /orders/{orderId}`：详情（含 `timeline`），顾客端**每 4 秒轮询**此接口刷新状态（FR-W09）。
- 越权：订单不属于本会话 → `4040`（不泄露其他桌订单是否存在）。

## 接口：顾客支付 / 取消

| 方法 | POST | 路径 | /api/v1/orders/{orderId}/pay · /cancel | 鉴权 | 顾客 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

- `/pay`：**仅 `paymentMode=online` 的联调用**（模拟支付成功，`pending_pay → pending_accept`）；线下模式调用返回 `4000`。M2 接入微信支付后由支付回调替代。
- `/cancel`：`pending_pay` / `pending_accept` 可取消；已接单后不可取消（联系店员走拒单）。

## 接口：商家订单列表

| 方法 | GET | 路径 | /api/v1/merchant/orders | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 请求参数

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| status | string | `pending_pay` / `pending_accept` / `cooking` / `completed` / `cancelled`，或 `pending_all`（待支付和待接单） |
| page / pageSize | number | 默认 1 / 20，最大 100 |
| date | string | 本地日期 `YYYY-MM-DD`（按门店时区切日） |
| keyword | string | 订单号 / 桌号模糊匹配 |

响应：`{ total, page, pageSize, list: [订单对象] }`，按 `createdAt` 倒序。读取前会顺带清理超时未支付订单。

## 接口：各状态订单数

| 方法 | GET | 路径 | /api/v1/merchant/orders/summary | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

```json
{ "pending_pay": 0, "pending_accept": 2, "cooking": 1, "completed": 8, "cancelled": 1, "pendingTotal": 2 }
```

用于 App 底部页签角标与顶部「待处理」压力提示（US-M003 / 设计考虑）。

## 接口：接单 / 拒单 / 完成 / 确认收款

| 方法 | POST | 路径 | /api/v1/merchant/orders/{orderId}/accept · reject · complete · confirm-payment | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

| 动作 | 前置状态 | 目标状态 | 附加行为 |
| --- | --- | --- | --- |
| `accept` | `pending_accept` | `cooking` | 写 `acceptedAt`、`acceptedBy`；线下模式补写 `paidAt`（= 确认收款，M-Q3 口径） |
| `reject` | `pending_pay` / `pending_accept` | `cancelled` | 必填 `reason`，写 `cancelledAt` 与 `rejectReason`，顾客端展示原因 |
| `complete` | `cooking` | `completed` | 写 `completedAt`；**不自动释放桌台**（顾客可能加菜） |
| `confirm-payment` | `pending_pay` | `pending_accept` | 写 `paidAt`，用于线上支付未接入前的收款确认 |

请求体（`reject`）：

```json
{ "reason": "菜品售罄" }
```

状态不允许 → `1006`；订单不属于本店 → `4040`。

## 接口：新订单事件轮询（M1 主通道）

| 方法 | GET | 路径 | /api/v1/merchant/orders/events | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 请求参数

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| since | number | 上次返回的 `cursor`；首次传 `0` |

### 响应 `data`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| cursor | number | 最后一条已返回事件的 ID；没有事件时保持请求游标，客户端须继续读取直至追平 |
| events[] | array | `{ id, type, orderId, payload, at }` |
| firstPoll | boolean | `true` 表示首次进入，只给游标不给历史事件 |

事件类型：`order.created`（新订单，触发铃声/震动/横幅）、`order.status`（状态变更，含 `from`/`to`）、`service_call.created`（呼叫服务）。

```json
{
  "cursor": 42,
  "firstPoll": false,
  "events": [
    { "id": 42, "type": "order.created", "orderId": "o1a2b3c4d5", "payload": { "orderId": "o1a2b3c4d5", "no": "o20261101005", "tableName": "3号桌", "status": "pending_accept", "total": 17400 }, "at": "2026-11-01T06:39:50Z" }
  ]
}
```

### 前端约定
- 建议间隔 5s（PRD 要求 ≤30s，余量充足）；App 回到前台立即 `GET /merchant/orders?status=pending_accept` 全量补拉（US-M002）；
- `firstPoll=true` 时不提醒，避免启动瞬间把历史事件全播一遍。

## 接口：SSE 事件推送（M2 预留）

| 方法 | GET | 路径 | /api/v1/merchant/stream?token=&since= | 鉴权 | 商家（token 查询参数） | 状态 | 已实现（M2 启用） |
| --- | --- | --- | --- | --- | --- | --- | --- |

`text/event-stream`，1s 扫描 + 15s 心跳；断线由浏览器 `retry: 3000` 自动重连。M2 换 WebSocket 时保持事件体结构不变。

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 初版：落地草案 §3.4 / §5，补充幂等键、`confirm-payment`、`summary`、`events` 游标语义 | — |

# 呼叫服务（P1 / M2）

> 来源：[接口草案 §3.6](../../../../docs/prd/prd-api-draft.md)。顾客端仅使用「呼叫」接口；呼叫列表与处理接口（`/merchant/service-calls`）属商家端，见接口草案，不在本文档范围。
>
> 本模块为 **P1，M2 交付**（FR-W13）。2026-11-04 起与后端正式实现（`app/backend`，[商家端接口总览](../../../../app/backend/docs/spec/api/merchant.md)）对齐：请求字段 `type` → `kind`，冷却错误码 `1006` → `1007`。

## 接口：顾客呼叫服务

| 方法 | POST | 路径 | /api/v1/service-calls | 鉴权 | 顾客（tableToken） | 状态 | 已对齐后端 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

顾客一键呼叫服务员或请求结账（`kind = bill`）。桌台由 `tableToken` 绑定；服务端做**冷却校验**（默认 1 分钟内同桌台同类型呼叫仅允许一次，前端倒计时同步拦截，见 [F-W013](../features/f-w013-call-service.md)）。呼叫成功后商家端收到提醒（商家端 US-M008）。

调用时机：① 呼叫服务员（加水 / 拿餐具等，`kind` 缺省 = `service`）；② 订单页点击「结账」请求商家前来收款（`kind: "bill"`，2026-11-02 需求，见 [changes/README.md](../changes/README.md)）。结账与普通呼叫**分别冷却**，互不挤占。

### 请求

Body（JSON）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| kind | string | 否 | 呼叫类型：`service` 普通呼叫（缺省）/ `bill` 结账呼叫 / `water`（预留）。结账与普通呼叫**分别冷却**，互不挤占 |
| note | string | 否 | 附言（如「加水」），透传商家端展示 |

```json
{ "kind": "bill" }
```

### 响应

`data` 字段（对齐后端 `service_call_dto` + `cooldownSeconds`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | string | 呼叫记录 ID |
| kind | string | 呼叫类型回显：`service` / `bill` / `water` |
| status | string | 处理状态：`pending` 待处理 / `resolved` 已处理 |
| table.id / table.name | string | 呼叫桌台 |
| note | string | 附言 |
| cooldownSeconds | integer | 冷却秒数（服务端配置下发，默认 60） |
| createdAt | string | 呼叫时间，ISO 8601 UTC |
| resolvedAt | string \| null | 处理时间（未处理为 null） |

```json
{
  "id": "sc20261101001",
  "kind": "bill",
  "status": "pending",
  "table": { "id": "t03", "name": "3号桌" },
  "note": "",
  "cooldownSeconds": 60,
  "createdAt": "2026-11-01T12:40:00Z",
  "resolvedAt": null
}
```

### 错误码

| code | HTTP | 场景 |
| --- | --- | --- |
| 401x | 401 | 会话失效，需重建会话 |
| 1007 | 429 | 同类呼叫冷却中（`service` / `bill` 分别计时；后端 `E_COOLDOWN`） |
| 1003 | 409 | 桌台已停用 |
| 500x | 500 | 服务器内部错误 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 依据接口草案 v0.1 拆分为顾客侧正式接口文档（草案状态，P1/M2 范围） | ZCode（AI 代拟，待评审） |
| 2026-11-02 | 激活 `type` 预留项支持结账呼叫（`checkout`），与普通呼叫分别冷却 | xiaohei987（用户需求）+ ZCode（实现） |
| 2026-11-04 | 对齐后端正式实现：请求 `type` → `kind`（`service` / `bill` / `water`），响应 `callId` → `id`、`type` → `kind` 并补 `status` / `note` / `resolvedAt`；冷却错误码 `1006` → `1007`（后端 `E_COOLDOWN`） | ZCode（AI 代拟） |

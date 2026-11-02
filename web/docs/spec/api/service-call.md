# 呼叫服务（P1 / M2）

> 来源：[接口草案 §3.6](../../../../docs/prd/prd-api-draft.md)。顾客端仅使用「呼叫」接口；呼叫列表与处理接口（`/merchant/service-calls`）属商家端，见接口草案，不在本文档范围。
>
> 本模块为 **P1，M2 交付**（FR-W13），接口为草案，M2 实现前需评审确认。

## 接口：顾客呼叫服务

| 方法 | POST | 路径 | /api/v1/service-calls | 鉴权 | 顾客（tableToken） | 状态 | 草案 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

顾客一键呼叫服务员或请求结账（`type = checkout`）。桌台由 `tableToken` 绑定；服务端做**冷却校验**（默认 1 分钟内同桌台同类呼叫仅允许一次，前端倒计时同步拦截，见 [F-W013](../features/f-w013-call-service.md)）。呼叫成功后商家端收到提醒（商家端 US-M008）。

调用时机：① 呼叫服务员（加水 / 拿餐具等，`type` 缺省）；② 订单页点击「结账」请求商家前来收款（`type: "checkout"`，2026-11-02 需求，见 [changes/README.md](../changes/README.md)）。

### 请求

Body（JSON）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| type | string | 否 | 呼叫类型：缺省 = 普通呼叫；`checkout` = 结账呼叫（2026-11-02 激活原预留项）。结账与普通呼叫**分别冷却**，互不挤占 |

```json
{ "type": "checkout" }
```

### 响应

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| callId | string | 呼叫记录 ID |
| type | string | 呼叫类型回显：`call` / `checkout` |
| table.id / table.name | string | 呼叫桌台 |
| cooldownSeconds | integer | 冷却秒数（默认 60，支持服务端下发以便调整） |
| createdAt | string | 呼叫时间，ISO 8601 UTC |

```json
{
  "callId": "sc20261101001",
  "type": "checkout",
  "table": { "id": "t03", "name": "3号桌" },
  "cooldownSeconds": 60,
  "createdAt": "2026-11-01T12:40:00Z"
}
```

### 错误码

| code | 场景 |
| --- | --- |
| 401x | 会话失效，需重建会话 |
| 1006 | 同类呼叫冷却中（`call` / `checkout` 分别计时；PRD v0.2 起 `1005` 已定义为「所选规格失效」，冷却码顺延为 `1006`，取值以正式接口评审为准） |
| 1003 | 桌台已停用 |
| 500x | 服务器内部错误 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 依据接口草案 v0.1 拆分为顾客侧正式接口文档（草案状态，P1/M2 范围） | ZCode（AI 代拟，待评审） |

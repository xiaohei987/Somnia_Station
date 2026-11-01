# 桌台会话

> 来源：[接口草案 §3.1 / §4.4](../../../../docs/prd/prd-api-draft.md)。本模块为顾客端点餐的**入口接口**：扫码后建立会话换取 `tableToken`，后续所有顾客侧请求携带该凭据。
>
> 通用约定：统一响应结构 `{code, message, data}`（`code=0` 成功）；时间 ISO 8601 UTC；HTTPS only。完整通用约定见接口草案 §1。

## 接口：建立桌台会话

| 方法 | POST | 路径 | /api/v1/sessions | 鉴权 | 无（扫码公开） | 状态 | 草案 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

顾客扫桌台码进入点餐页后调用：以 `tableCode` 换取桌台会话凭据 `tableToken`，并一次性返回桌台与门店信息，供点餐页首屏展示（门店名 · 桌台号、公告、营业状态）。对应功能文档 [F-W001 扫码进入点餐页](../features/f-w001-scan-enter.md)。

调用时机：扫码进入且本地无有效会话时；会话失效（`401x`）时重建（见 [ADR-0003](../../adr/0003-table-session-auth.md)）。

### 请求

Body（JSON）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| tableCode | string | 是 | 桌台唯一编码，来自扫码 URL `/t/{tableCode}` |
| deviceInfo | object | 否 | 设备信息，用于日志与统计，如 `{ "ua": "..." }` |

```json
{ "tableCode": "t-a1b2c3", "deviceInfo": { "ua": "…" } }
```

### 响应

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| tableToken | string | 桌台会话凭据，后续以 `Authorization: Bearer <tableToken>` 携带 |
| table.id | string | 桌台 ID |
| table.name | string | 桌台名（如「3号桌」） |
| store.name | string | 门店名 |
| store.announcement | string | 门店公告（可为空） |
| store.open | boolean | 是否营业中（false 时下单将被拦截，错误码 1002） |

```json
{
  "tableToken": "tt_xxx",
  "table": { "id": "t03", "name": "3号桌" },
  "store": { "name": "XX 饭店", "announcement": "欢迎光临", "open": true }
}
```

### 会话约定（待评审确认项）

- 同一桌台 30 分钟内重复调用，应延续会话（客户端据此保留未提交购物车，见 F-W001 / F-W006）；
- `tableToken` 有效期与刷新机制后端选型（总体 PRD Q5）后补充；
- `tableToken` 与购物车的本地存储与隔离策略见 [ADR-0003](../../adr/0003-table-session-auth.md)。

### 错误码

| code | 场景 |
| --- | --- |
| 404x | 桌台码无效 |
| 1003 | 桌台已停用 |
| 500x | 服务器内部错误 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 依据接口草案 v0.1 拆分为顾客侧正式接口文档（草案状态） | ZCode（AI 代拟，待评审） |

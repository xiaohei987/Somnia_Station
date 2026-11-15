# 桌台会话

> 来源：[接口草案 §3.1 / §4.4](../../prd/prd-api-draft.md)。本模块为顾客端点餐的**入口接口**：扫码后建立会话换取 `tableToken`，后续所有顾客侧请求携带该凭据。
>
> 通用约定：统一响应结构 `{code, message, data}`（`code=0` 成功）；时间 ISO 8601 UTC；HTTPS only。完整通用约定见接口草案 §1。

## 接口：建立桌台会话

| 方法 | POST | 路径 | /api/v1/sessions | 鉴权 | 无（扫码公开） | 状态 | 已实现（后端已落地并联调核销 2026-11-06） |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

顾客扫桌台码进入点餐页后调用：以 `tableCode` 换取桌台会话凭据 `tableToken`，并一次性返回桌台与门店信息，供点餐页首屏展示（门店名 · 桌台号、公告、营业状态）。对应功能文档 [F-W001 扫码进入点餐页](../features/web/f-w001-scan-enter.md)。

调用时机：扫码进入且本地无有效会话时；会话失效（`401x`）时重建（见 [ADR-0003](../../adr/web-0003-table-session-auth.md)）。

### 请求

Body（JSON）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| tableCode | string | 是 | 桌台唯一编码，来自扫码 URL `/t/{tableCode}` |
| deviceInfo | object | 否 | 设备信息，用于日志与统计，如 `{ "ua": "..." }` |
| previousToken | string | 否 | 会话失效后传入原桌台凭据以延续同一会话；不传则创建独立会话 |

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
| store.open | boolean | 商家手动设置的持久化营业状态（false 时新订单返回 1002）；刷新门店信息时更新 |

```json
{
  "tableToken": "tt_xxx",
  "table": { "id": "t03", "name": "3号桌" },
  "store": { "name": "XX 饭店", "announcement": "欢迎光临", "open": true }
}
```

### 会话约定（已实现）

- 本地已有会话时直接恢复；失效时携带 `previousToken` 延续原会话，使其仍可读取原订单。服务端校验原凭据未吊销且属于此桌，续期沿用原 token；无凭据时创建独立会话；
- 有效期由后端配置，响应 `expiresAt`；购物车按桌台单独保存 30 分钟；
- `tableToken` 与购物车的本地存储与隔离策略见 [ADR-0003](../../adr/web-0003-table-session-auth.md)。

### 错误码

| code | 场景 |
| --- | --- |
| 404x | 桌台码无效 |
| 1003 | 桌台已停用 |
| 4011 | 原凭据不存在、已吊销或不属于此桌 |
| 500x | 服务器内部错误 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 依据接口草案 v0.1 拆分为顾客侧正式接口文档（草案状态） | ZCode（AI 代拟，待评审） |

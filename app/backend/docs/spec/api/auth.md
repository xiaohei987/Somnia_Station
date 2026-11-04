# 认证与会话（auth）

上游：顾客端 US-W001 / FR-W01；商家端 US-M001 / FR-M01。

## 接口：扫码建立桌台会话

| 方法 | POST | 路径 | /api/v1/sessions | 鉴权 | 无（凭桌台码） | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述
顾客扫桌台二维码进入 `/t/{tableCode}` 后调用。服务端校验桌台有效、未停用，签发匿名桌台会话 `tableToken`，并记录扫码埋点（`usage_logs.event=scan`）。

### 请求

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| tableCode | string | 是 | 桌台码，来自二维码 URL |
| deviceInfo | object | 否 | 设备信息，如 `{ "ua": "..." }`，仅作排查用 |

```json
{ "tableCode": "t-a1b2c3", "deviceInfo": { "ua": "Mozilla/5.0 (iPhone)" } }
```

### 响应 `data`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| tableToken | string | 后续顾客接口的 Bearer token（`tt_` 前缀） |
| expiresAt | string | 会话过期时间（ISO8601 UTC） |
| table | object | 桌台对象（见下） |
| store | object | 门店对象（见下） |

```json
{
  "tableToken": "tt_x9f...",
  "expiresAt": "2026-11-01T16:30:00Z",
  "table": { "id": "tb0a1b2c3", "name": "3号桌", "status": "free", "tableCode": "t-a1b2c3", "seats": 4, "enabled": true, "sort": 1, "openOrderCount": 0 },
  "store": { "id": "s01", "name": "和风小馆（演示店）", "announcement": "扫码点餐 …", "themeColor": "#ff6b35", "defaultDiners": 2, "paymentMode": "offline", "open": true }
}
```

### 错误码

| code | 场景 |
| --- | --- |
| 4041 | 桌台码不存在 |
| 1003 | 桌台已停用 |
| 4000 | 参数校验失败 |

## 接口：商家登录

| 方法 | POST | 路径 | /api/v1/auth/merchant/login | 鉴权 | 无 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 请求

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| username | string | 是 | 账号（v1 由后台配置，见 M-Q1） |
| password | string | 是 | 密码 |

### 响应 `data`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| accessToken | string | Bearer token，内含 `role` 与 `storeId` |
| expiresIn | number | 有效期（秒），默认 43200 |
| user | object | `{ id, username, displayName, role, store: { id, name } }` |

```json
{
  "accessToken": "eyJzdWIiOiJzdDAwMSIs...",
  "expiresIn": 43200,
  "user": { "id": "st0001", "username": "manager", "displayName": "李店长", "role": "manager", "store": { "id": "s01", "name": "和风小馆（演示店）" } }
}
```

### 错误码

| code | 场景 |
| --- | --- |
| 4010 | 账号或密码错误 / 账号停用 |

## 接口：当前登录用户

| 方法 | GET | 路径 | /api/v1/auth/merchant/me | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

用于 App 启动时校验本地 token 是否仍有效（`4010` 即跳登录页）。响应 `data.user` 同上。

## 接口：退出登录

| 方法 | POST | 路径 | /api/v1/auth/merchant/logout | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

无状态 token，服务端不做黑名单：客户端丢弃即可。若需强制下线，用「停用账号」或缩短 TTL（ADR-0001 后果中已记录该限制）。

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 初版（对应接口草案 §3.1 落地） | — |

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
| previousToken | string | 否 | 续期时提供原凭据；须属于该桌且未吊销，续期保留会话身份与 token；不传则新建独立会话 |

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
| refreshToken | string | 续期凭据，应安全保存 |
| idleExpiresAt / absoluteExpiresAt | number | Unix 秒，闲置和绝对期限 |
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

用于 App 启动时校验本地 token。`4010` 的分类与续期处理见 [商家认证与续期](merchant-auth.md)。响应 `data.user` 同上。

## 接口：退出登录

| 方法 | POST | 路径 | /api/v1/auth/merchant/logout | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

撤销当前设备会话，其他设备不受影响。旧 token 无服务端会话，`serverRevoked=false`。详细契约见 [商家认证与续期](merchant-auth.md)。

## 接口：商家续期

`POST /api/v1/auth/merchant/refresh` 使用请求体传递续期凭据和请求标识，详见 [商家认证与续期](merchant-auth.md)。

## 接口：使用续期凭据退出

`POST /api/v1/auth/merchant/logout-session` 在请求体传递 `refreshToken`，轮换中还须传递相同的 `requestId`，撤销当前设备会话。适用于 access 已过期或另一个标签页正在续期；`serverRevoked` 表示服务端是否找到并撤销该会话。

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 初版（对应接口草案 §3.1 落地） | — |

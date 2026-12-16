# 接口文档（Spec · API）

> 状态：**已实现并与代码一致**（`app/backend/somnia`）。`backend-*.md` 为《[接口草案](../../prd/prd-api-draft.md)》（已取代，仅作设计参考）落地的**正式版本**；`web-*.md` 为顾客端接口文档，已实现（总览见 [web-overview.md](web-overview.md)）；商家 App 集成约定见 [app-integration.md](app-integration.md)。草案与正式文档冲突时，**以正式文档为准**，并走变更流程登记到 [`changes/backend.md`](../changes/backend.md)。
>
> 在线可交互文档（随代码自动生成）：`http://<host>:8000/api/docs`，OpenAPI JSON：`/api/openapi.json`。

## 1. 通用约定

| 项 | 约定 |
| --- | --- |
| Base URL | `http://<host>:8000/api/v1`（内网 HTTP；公网部署前置 HTTPS） |
| 风格 | RESTful + JSON；资源用复数，动作型操作用动词子资源（`/orders/{id}/accept`） |
| 响应结构 | `{ "code": 0, "message": "ok", "data": { } }`，`code=0` 成功 |
| 时间 | ISO 8601 UTC，如 `2026-11-01T12:30:00Z`；「今日」按 `UTC+8` 计算 |
| 金额 | **整数分**，全链路无浮点 |
| 分页 | 请求 `?page=1&pageSize=20`，响应 `data: { total, page, pageSize, list }` |
| ID | 字符串；订单号形如 `o20261101001`（`o` + 本地日期 + 当日序号） |
| HTTP 状态 | 成功 200；业务错误按语义给 400/401/403/404/409，响应体始终是上述结构 |
| 幂等 | 下单支持 `clientOrderNo`（同会话内唯一），重复提交返回原订单 |
| 字符集 | UTF-8；请求体 `Content-Type: application/json`（图片上传除外） |

## 2. 鉴权

| 端 | 获取方式 | 携带方式 | 有效期 |
| --- | --- | --- | --- |
| 顾客（桌台会话） | `POST /sessions`（扫码，body 带 `tableCode`）→ `tableToken` | `Authorization: Bearer <tableToken>` | 4 小时（可配 `SOMNIA_TABLE_TTL_HOURS`） |
| 商家（账号） | `POST /auth/merchant/login` → `accessToken` | `Authorization: Bearer <accessToken>` | 12 小时（可配 `SOMNIA_MERCHANT_TTL_HOURS`） |

- 商家采用统一商家账号（ADR-0003）：单一商家角色，服务端不再区分店员/店长角色。token/用户信息中的 `role` 字段为遗留兼容（恒为 `manager`），新代码不得依赖。
- 测试员身份由服务端绑定测试门店，登录响应 `user.isTester` 为 true；测试门店收款接口禁止访问。详见[认证契约](backend-merchant-auth.md)。
- 测试数据生成、重置及结果查询见[测试工作台接口](backend-test-tools.md)，仅测试员可调用。
- 旧版读接口仍兼容查询参数 token；新客户端应使用 Authorization header，避免凭据进入 URL 和日志。商家会话续期及错误分类见 [认证契约](backend-merchant-auth.md)。
- 顾客 token 只能看/操作自己会话的订单（`4040`），跨桌不可见。

## 3. 错误码表

| code | HTTP | 含义 | 典型场景 |
| --- | --- | --- | --- |
| 0 | 200 | 成功 | — |
| 4000 | 400 | 参数错误 | 缺字段、金额/数量非法、日期格式错 |
| 4010 | 401 | 未认证 / token 无效 | 未带 token、签名错、账号密码错 |
| 4011 | 401 | 桌台会话失效 | 过期、被吊销 |
| 4030 | 403 | 无权限 | 越权调用（如非测试员调测试工具、测试门店访问收款接口） |
| 4040 | 404 | 资源不存在 | 订单/菜品/桌台不存在 |
| 4041 | 404 | 桌台码无效 | 二维码贴错、桌台已删除 |
| 1001 | 409 | 菜品售罄 / 已下架 | 下单时该菜不可点 |
| 1002 | 409 | 门店未营业 | 门店手动下线时下单 |
| 1003 | 409 | 桌台已停用 | 桌台被停用后仍扫码 |
| 1004 | 409 | 桌号已存在 | 新增/改名桌台冲突 |
| 1005 | 409 | 所选规格失效 | 顾客需移除或重新选择；幂等命中返回原订单 `code=0` |
| 1006 | 409 | 状态不允许该操作 | 已完成订单再次接单 |
| 1007 | 429 | 操作过于频繁 | 呼叫服务 60s 冷却 |
| 1008 | 409 | 确认价格不一致 | 重新同步菜单并确认新价格 |
| 5020 | 503 | 更新服务上游不可用 | Gitee 不可达、超时或 `update.json` 不符合契约；App 提示检查失败 |
| 5000 | 500 | 服务器内部错误 | 未捕获异常（服务端日志有堆栈） |

## 4. 接口索引

### 4.1 系统

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| GET | `/health` | — |
| GET | `/system/addresses` | — |

### 4.2 认证与会话 → [auth.md](backend-auth.md)

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| POST | `/sessions` | 顾客（扫码） |
| POST | `/auth/merchant/login` | — |
| POST | `/auth/merchant/refresh` | 续期凭据（请求体） |
| GET | `/auth/merchant/me` | 商家 |
| POST | `/auth/merchant/logout` | 商家 |
| POST | `/auth/merchant/logout-session` | 续期凭据（请求体） |

### 4.3 菜单与桌台（顾客） → [menu.md](backend-menu.md)

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| GET | `/tables`（选桌列表） | 顾客会话 |
| GET | `/session-context` | 顾客会话 |
| GET | `/tables/{tableCode}` | — |
| GET | `/menu` | —（只读） |

### 4.4 订单 → [orders.md](backend-orders.md)

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| POST | `/orders` | 顾客 |
| GET | `/orders` | 顾客 |
| GET | `/orders/{orderId}` | 顾客 |
| POST | `/orders/{orderId}/pay` | 顾客（仅 `paymentMode=online` 联调） |
| POST | `/orders/{orderId}/cancel` | 顾客 |
| GET | `/merchant/orders` | 商家 |
| GET | `/merchant/orders/summary` | 商家 |
| GET | `/merchant/orders/pending-snapshot` | 商家 |
| GET | `/merchant/orders/{orderId}` | 商家 |
| POST | `/merchant/orders/{orderId}/accept` | 商家 |
| POST | `/merchant/orders/{orderId}/reject` | 商家 |
| POST | `/merchant/orders/{orderId}/complete` | 商家 |
| POST | `/merchant/orders/{orderId}/confirm-payment` | 商家 |
| GET | `/merchant/orders/events` | 商家 |
| GET | `/merchant/stream` | 商家（SSE，M2） |

### 4.5 门店 / 桌台 / 菜品 / 上传 / 呼叫 → [merchant.md](backend-merchant.md)

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| GET / PUT | `/merchant/store` | 商家 |
| GET | `/merchant/tables` | 商家 |
| POST / PUT / DELETE | `/merchant/tables[/{id}]` | 商家 |
| POST | `/merchant/tables/{id}/release` | 商家 |
| GET | `/merchant/tables/{id}/qrcode` `.png` `.svg` | 商家 |
| POST | `/merchant/tables/{id}/qrcode/regenerate` | 商家 |
| GET | `/merchant/dishes` | 商家 |
| POST / PUT / DELETE | `/merchant/dishes[/{id}]` | 商家 |
| PATCH | `/merchant/dishes/{id}/status` | 商家 |
| POST | `/merchant/dishes/batch-delete` | 商家 |
| PATCH | `/merchant/dishes/batch-status` | 商家 |
| GET | `/merchant/categories` | 商家 |
| POST / PUT / DELETE | `/merchant/categories[/{id}]` | 商家 |
| POST | `/merchant/uploads` | 商家 |
| POST | `/service-calls` | 顾客 |
| GET | `/merchant/service-calls` | 商家 |
| POST | `/merchant/service-calls/{id}/resolve` | 商家 |

### 4.6 统计 → [stats.md](backend-stats.md)

| 方法 | 路径 |
| --- | --- |
| GET | `/merchant/stats/summary` |
| GET | `/merchant/stats/dishes/top` |
| GET | `/merchant/stats/revenue` |

### 4.7 桌台结算（试点） → [checkout.md](backend-checkout.md)

接口和设置入口可供隔离账号试点；用户已接受同额意外转账可能错配的试点残余风险，真实设备验收暂缓。

### 4.8 内置收款监听 → [payment-listener.md](backend-payment-listener.md)

商家自动授权设备、心跳和线索上报，使用设备专用凭据及 HTTPS；真实到账和设备格式仍需验收。

### 4.9 测试工作台 → [test-tools.md](backend-test-tools.md)

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| POST | `/merchant/test-tools/operations` | 测试员（隔离测试门店） |
| GET | `/merchant/test-tools/operations/{requestId}` | 测试员（隔离测试门店） |

### 4.10 商家 App 更新 → [backend-app-update.md](backend-app-update.md)

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| GET | `/app/update?channel=stable\|beta` | —（公开只读） |

## 5. 订单状态机（服务端强制）

```
pending_pay ──pay/confirm-payment──▶ pending_accept ──accept──▶ cooking ──complete──▶ completed
     │                                   │
     │ 超时 15min / 顾客取消               │ 拒单（需原因）
     ▼                                   ▼
  cancelled ◀───────────────────────── cancelled      （completed / cancelled 为终态）
```

| 状态 | 含义 | 允许迁移 |
| --- | --- | --- |
| `pending_pay` | 待支付（仅 `paymentMode=online`） | → `pending_accept`、`cancelled` |
| `pending_accept` | 待接单（线下模式下单即进入此态） | → `cooking`、`cancelled` |
| `cooking` | 制作中 | → `completed` |
| `completed` | 已完成 | 终态 |
| `cancelled` | 已取消（含拒单原因） | 终态 |

每次迁移写 `order_status_logs`（from / to / operator / reason / at），并产出 `order.status` 事件。

## 6. 变更流程

1. 改接口先改本目录文档 + 在 [`../changes/backend.md`](../changes/backend.md) 登记；
2. 依赖该接口的功能文档、Flutter 端适配同步跟进；
3. 破坏性变更（字段删改、路径调整、状态机变动）需在团队群同步评审。

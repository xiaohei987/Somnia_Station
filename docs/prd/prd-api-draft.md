# PRD · 接口草案 —— Somnia Station

| 项 | 内容 |
| --- | --- |
| 文档版本 | v0.2 |
| 状态 | 已取代（Superseded）：正式契约见 [`docs/spec/api/`](../spec/api/README.md)，本稿仅作产品设计参考保留 |
| 编写日期 | 2026-11-01 |
| 下游落地 | 已拆分至各端 `docs/spec/api/` 成为正式接口文档 |

> 本文档定义接口**边界与契约形态**，供前端（web/app）与后端并行设计参考。它不是最终 API 规范——后端框架、部署方式确定后，以各端 `docs/spec/api/` 的正式接口文档为准。
>
> **2026-11-01 更新：后端选型已确定并完成 MVP 实现（`docs/adr/backend-0001`），正式接口文档已落到 [`docs/spec/api/`](../spec/api/README.md)，与本草案冲突时以正式文档为准。** 草案中遗留的待定项（支付分支、提醒机制、图片上传、错误码表）均已在正式文档中拍实。

## 1. 通用约定

- **Base URL**：`https://api.<domain>/api/v1`（域名与部署待定，见 Q5）；
- **风格**：RESTful + JSON。资源名用复数，动作型操作用动词子资源（如 `/orders/{id}/accept`）；
- **统一响应结构**：

```json
{ "code": 0, "message": "ok", "data": { } }
```

  - `code = 0` 表示成功，非 0 为业务错误码（见 §6）；
- **时间**：ISO 8601 UTC，如 `2026-11-01T12:30:00Z`；
- **金额**：整数（单位：分），全链路禁止浮点；
- **分页**：请求 `?page=1&pageSize=20`，响应 `data` 内含 `total` 与 `list`；
- **ID**：字符串型（如 `o20261101001`），具体生成策略后端定。

## 2. 鉴权方案（草案）

| 端 | 方式 | 说明 |
| --- | --- | --- |
| 顾客端 | 桌台匿名会话 | 扫码后 `POST /sessions` 以 tableCode 换取 `tableToken`，后续携带于 `Authorization: Bearer <tableToken>`；下单自动绑定该桌台 |
| 商家端 | 账号登录 JWT | `POST /auth/merchant/login` 返回 `accessToken`；携带于 `Authorization: Bearer` |
| 角色模型 | 统一商家账号（ADR-0003，2026-11-07 实施） | 单一商家角色，服务端不再区分店员/店长；`role` 字段遗留兼容 |

安全要求：HTTPS only；token 有效期与刷新机制在后端选型后补充。

## 3. 模块与接口清单

### 3.1 认证与会话

| 方法 | 路径 | 角色 | 说明 |
| --- | --- | --- | --- |
| POST | `/sessions` | 顾客 | 扫码建立桌台会话，body：`{ tableCode, deviceInfo? }` → `tableToken` + 桌台/门店信息 |
| POST | `/auth/merchant/login` | 商家 | 登录 → `accessToken` + 用户信息（角色、所属门店） |

### 3.2 门店与桌台

| 方法 | 路径 | 角色 | 说明 |
| --- | --- | --- | --- |
| GET | `/tables/{tableCode}` | 顾客 | 桌台 + 门店信息（门店名、公告、是否营业中）；无效返回 404x |
| GET | `/merchant/tables` | 商家 | 桌台列表（含状态：空闲/就餐中） |
| POST | `/merchant/tables` | 商家 | 新增桌台（桌号唯一） |
| PUT | `/merchant/tables/{id}` | 商家 | 编辑桌台 |
| DELETE | `/merchant/tables/{id}` | 商家 | 停用桌台 |
| GET | `/merchant/tables/{id}/qrcode` | 商家 | 获取桌台二维码（PNG 图片或内容 URL） |
| GET | `/merchant/store` | 商家 | 门店信息 |
| PUT | `/merchant/store` | 商家 | 修改门店信息（名称/公告/手动上下线；旧时间字段仅兼容） |

### 3.3 菜单

| 方法 | 路径 | 角色 | 说明 |
| --- | --- | --- | --- |
| GET | `/menu` | 顾客 | 当前门店**上架**菜单（分类 + 菜品，含售罄、价格与规格组） |
| GET | `/merchant/dishes` | 商家 | 全量菜品（含已下架、含规格组） |
| POST | `/merchant/dishes` | 商家 | 新增菜品（可含规格组配置） |
| PUT | `/merchant/dishes/{id}` | 商家 | 修改菜品（价格/名称/描述/图片/规格组） |
| PATCH | `/merchant/dishes/{id}/status` | 商家 | 状态切换，body：`{ "status": "on" \| "off" \| "soldout" }` |
| POST | `/merchant/categories` | 商家 | 新增分类 |
| PUT / DELETE | `/merchant/categories/{id}` | 商家 | 编辑 / 删除分类 |

### 3.4 订单

| 方法 | 路径 | 角色 | 说明 |
| --- | --- | --- | --- |
| POST | `/orders` | 顾客 | 下单（明细含规格、用餐方式 `dine_in` / `takeaway`【M2】、就餐人数、备注）→ 订单对象；打包自取单额外返回 `pickupNo` |
| GET | `/orders/{id}` | 顾客 | 订单详情（顾客端轮询状态用） |
| GET | `/merchant/orders?status=&page=` | 商家 | 订单列表（按状态筛选，时间倒序） |
| GET | `/merchant/orders/{id}` | 商家 | 订单详情 |
| POST | `/merchant/orders/{id}/accept` | 商家 | 接单：待接单 → 制作中 |
| POST | `/merchant/orders/{id}/reject` | 商家 | 拒单，body：`{ "reason": "..." }` → 已取消 |
| POST | `/merchant/orders/{id}/complete` | 商家 | 完成：制作中 → 已完成 |
| GET | `/merchant/orders/events?since=` | 商家（候选） | 新订单事件轮询；若 Q4 选 WebSocket 则升级为推送通道 |

### 3.5 统计

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/merchant/stats/summary?date=today` | 今日概览（营收/单量/客单价/已完成与已取消） |
| GET | `/merchant/stats/dishes/top?range=&limit=` | 菜品销量 TOP |
| GET | `/merchant/stats/revenue?from=&to=` | 营收与订单数趋势 |

### 3.6 呼叫服务（P1 / M2）

| 方法 | 路径 | 角色 | 说明 |
| --- | --- | --- | --- |
| POST | `/service-calls` | 顾客 | 顾客呼叫（带冷却校验） |
| GET | `/merchant/service-calls` | 商家 | 呼叫列表 |
| POST | `/merchant/service-calls/{id}/resolve` | 商家 | 标记已处理 |

## 4. 关键接口示例

### 4.1 顾客下单 `POST /orders`

请求：

```json
{
  "diningType": "dine_in",
  "items": [
    { "dishId": "d1001", "skuId": "d1001-mid-spicy-large", "quantity": 2 },
    { "dishId": "d1003", "quantity": 1 }
  ],
  "diners": 3,
  "note": "不要香菜"
}
```

> `skuId` 是「菜品 + 规格组合」的销售单元 ID（多规格菜品必传；无规格菜品可省略，服务端回退到默认 SKU）。口味类偏好（如辣度）应通过结构化规格表达，`note` 仅承接规格无法覆盖的自由备注。

响应 `data`：

```json
{
  "orderId": "o20261101001",
  "status": "pending_pay",
  "diningType": "dine_in",
  "table": { "id": "t03", "name": "3号桌" },
  "amount": { "total": 16600 },
  "items": [
    { "dishId": "d1001", "skuId": "d1001-mid-spicy-large", "name": "水煮鱼", "specs": ["中辣", "大份"], "price": 6300, "quantity": 2 }
  ],
  "createdAt": "2026-11-01T12:30:00Z"
}
```

> 多规格时 `price` 为按差价计算后的实际单价（5800 基准价 + 500 大份差价）。打包自取单（M2）为 `"diningType": "takeaway"`，无 `table` 字段，改为返回 `"pickupNo": "P-17"`。

失败示例（菜品售罄）：`{ "code": 1001, "message": "菜品「酸梅汤」已售罄", "data": null }`

### 4.2 商家接单 `POST /merchant/orders/{id}/accept`

响应 `data`：

```json
{ "orderId": "o20261101001", "status": "cooking", "acceptedAt": "2026-11-01T12:32:10Z" }
```

### 4.3 顾客菜单 `GET /menu`

响应 `data`（节选）：

```json
{
  "categories": [
    {
      "id": "c01",
      "name": "热菜",
      "sort": 1,
      "dishes": [
        {
          "id": "d1001",
          "name": "水煮鱼",
          "price": 5800,
          "specs": [
            {
              "groupId": "sg01", "name": "辣度", "required": true,
              "options": [
                { "id": "op01", "name": "不辣", "priceDelta": 0 },
                { "id": "op02", "name": "中辣", "priceDelta": 0 }
              ]
            },
            {
              "groupId": "sg02", "name": "份量", "required": true,
              "options": [
                { "id": "op03", "name": "小份", "priceDelta": 0 },
                { "id": "op04", "name": "大份", "priceDelta": 500 }
              ]
            }
          ],
          "image": "https://…/d1001.jpg",
          "description": "…",
          "monthlySales": 321,
          "status": "on"
        }
      ]
    }
  ]
}
```

> `price` 为基准价，实际单价 = 基准价 + 所选各规格选项 `priceDelta` 之和；`specs` 缺失或为空数组表示无规格菜品（顾客端直接以基准价加购）。

### 4.4 桌台会话 `POST /sessions`

请求：`{ "tableCode": "t-a1b2c3", "deviceInfo": { "ua": "…" } }`

响应 `data`：

```json
{
  "tableToken": "tt_xxx",
  "table": { "id": "t03", "name": "3号桌" },
  "store": { "name": "XX 饭店", "announcement": "欢迎光临", "open": true }
}
```

## 5. 订单状态机（接口侧约定）

| 状态值 | 含义 | 允许迁移 |
| --- | --- | --- |
| `pending_pay` | 待支付 | → `pending_accept`（支付/收款确认）、`cancelled`（超时） |
| `pending_accept` | 待接单 | → `cooking`（商家接单）、`cancelled`（商家拒单） |
| `cooking` | 制作中 | → `completed` |
| `completed` | 已完成 | 终态 |
| `cancelled` | 已取消 | 终态（含拒单原因） |

> `pending_pay` 是否独立存在取决于支付方案（Q1）。MVP 线下收款可简化为：顾客下单直接进入 `pending_accept`，商家在 App 内点「确认收款」后接单；在线支付上线后恢复完整状态机。**接口评审时必须先拍板这一点。**

## 6. 错误码约定（草案）

| code | 含义 |
| --- | --- |
| 0 | 成功 |
| 401x | 未认证 / 会话失效（需重新建立会话或登录） |
| 403x | 无权限（如非测试员调用测试工具） |
| 404x | 资源不存在（桌台码无效、订单不存在等） |
| 1001 | 菜品已售罄，下单失败 |
| 1002 | 门店未营业，下单失败 |
| 1003 | 桌台已停用 |
| 1004 | 桌台号已存在（桌台管理） |
| 1005 | 所选规格已失效或被调整，下单失败 |
| 500x | 服务器内部错误 |

> 完整错误码表在正式接口文档中维护，本表仅约定骨架。

## 7. 待选型后补充的内容

- WebSocket / 推送协议与消息格式（Q4、ADR D5）；
- 文件（菜品图片）上传方式：直传对象存储还是经服务端中转（Q5）；
- 支付下单与回调接口（Q1 确定后）；
- 后端框架、数据库、部署形态（Q5）。

## 8. 变更记录

| 日期 | 版本 | 变更 | 提出人 |
| --- | --- | --- | --- |
| 2026-11-01 | v0.1 | 初稿 | — |
| 2026-11-01 | v0.2 | 菜品模型新增规格组（specs/priceDelta）与销售单元（skuId）；下单接口新增 diningType（堂食/打包自取）与打包单 pickupNo；新增错误码 1005 | 产品决策：多规格进 M1、打包自取（扫桌台码后选择）进 M2 |
| 2026-11-01 | v0.2 | 标注下游落地位置（`docs/spec/api/`）；后端 MVP 已实现，草案待定项已在正式文档拍实 | — |

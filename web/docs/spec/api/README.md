# 顾客端 · 接口文档（Spec · API）

## 当前状态：正式接口已可用

正式接口文档（后端实现同步）：[`backend/docs/spec/api/`](../../../../backend/docs/spec/api/README.md)，在线可交互：`http://<host>:8000/api/docs`。

历史草案：[docs/prd/prd-api-draft.md](../../../../docs/prd/prd-api-draft.md)（已被正式文档覆盖）。

顾客端只使用「角色 = 顾客」的接口：`POST /sessions`、`GET /tables/{tableCode}`、`GET /menu`、`POST /orders`、`GET /orders`、`GET /orders/{id}`、`POST /service-calls`（P1）。

## 接口文档索引

| 模块 | 正式文档 | 状态 |
| --- | --- | --- |
| 桌台会话 | [`backend/docs/spec/api/auth.md`](../../../../backend/docs/spec/api/auth.md) | 已实现 |
| 菜单 / 桌台信息 | [`backend/docs/spec/api/menu.md`](../../../../backend/docs/spec/api/menu.md) | 已实现 |
| 下单 / 订单状态 | [`backend/docs/spec/api/orders.md`](../../../../backend/docs/spec/api/orders.md) | 已实现 |
| 呼叫服务 | [`backend/docs/spec/api/merchant.md`](../../../../backend/docs/spec/api/merchant.md) §呼叫服务 | 已实现（P1） |

> 本端如需二次拆解（一模块一文档、附 Flutter 侧封装约定），按下方模板在本目录创建，勿复制事实到两处。

## 接口文档模板

````markdown
# 模块名

## 接口：<接口名>

| 方法 | GET/POST/PUT/... | 路径 | /api/v1/... | 鉴权 | 顾客/商家 | 状态 | 草案/已确认/已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述
接口用途、调用时机。

### 请求
- 路径参数 / Query / Body 字段表：名称、类型、必填、说明

### 响应
- `data` 字段表 + JSON 示例

### 错误码
| code | 场景 |
| --- | --- |

### 变更记录
| 日期 | 变更 | 提出人 |
````

## 约定

- 正式接口文档与后端实现不一致时，以评审后的接口文档为准，并走变更流程；
- 接口契约变更必须同步：本文档 + 依赖它的功能文档 + `changes.md`；
- 金额一律整数（分）、时间一律 ISO 8601 UTC（见草案 §1 通用约定）。

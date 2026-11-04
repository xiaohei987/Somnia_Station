# 商家端 · 接口文档（Spec · API）

## 当前状态：正式接口已可用

正式接口文档（与后端实现同步）：[`app/backend/docs/spec/api/`](../../../../app/backend/docs/spec/api/README.md)，在线可交互：`http://<host>:8000/api/docs`。

历史草案：[docs/prd/prd-api-draft.md](../../../../docs/prd/prd-api-draft.md)（已被正式文档覆盖）。

商家端使用「角色 = 商家」的接口（含店长专属接口，见正式文档各表的鉴权列，服务端强制 `4030` 鉴权失败）。

## 接口文档索引

| 模块 | 正式文档 | 状态 |
| --- | --- | --- |
| 登录与登录态 | [`app/backend/docs/spec/api/auth.md`](../../../../app/backend/docs/spec/api/auth.md) | 已实现 |
| 订单列表/详情/接单/拒单/完成/事件轮询 | [`app/backend/docs/spec/api/orders.md`](../../../../app/backend/docs/spec/api/orders.md) | 已实现 |
| 门店设置/桌台/二维码/菜品/分类/上传/呼叫 | [`app/backend/docs/spec/api/merchant.md`](../../../../app/backend/docs/spec/api/merchant.md) | 已实现 |
| 营业统计 | [`app/backend/docs/spec/api/stats.md`](../../../../app/backend/docs/spec/api/stats.md) | 已实现 |

> 本端如需二次拆解（一模块一文档 + Flutter 侧 dio 封装约定、错误码映射表），按下方模板在本目录创建，勿复制事实到两处。

## 接口文档模板

````markdown
# 模块名

## 接口：<接口名>

| 方法 | GET/POST/PUT/... | 路径 | /api/v1/... | 鉴权 | 店员/店长 | 状态 | 草案/已确认/已实现 |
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
- 接口契约变更必须同步：本文档 + 依赖它的功能文档 + `changes/`；
- 店长专属接口（门店设置、统计、桌台/分类写操作）在文档中显式标注角色，服务端必须鉴权（对应 FR-M15）；
- 金额一律整数（分）、时间一律 ISO 8601 UTC（见草案 §1 通用约定）。

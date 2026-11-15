# 菜单与桌台（顾客端只读）

上游：顾客端 US-W002 / US-W003 / FR-W02~W05；实时性要求 FR-W03、M 端 FR-M08（改动 ≤10s 生效）。

## 接口：可选桌台列表（选桌）

| 方法 | GET | 路径 | /api/v1/tables | 鉴权 | 桌台会话 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述
返回本店可选桌台及占用状态，供顾客端「餐桌号」页选桌 / 切桌（2026-11-02 选桌需求；顾客端草案详单见 [web-table.md](web-table.md)）。仅返回当前会话所属门店的启用桌台，包括隔离测试门店；无有效会话返回 401x。此项是破坏性变更，后端与新 Web 构建须同时发布。

### 响应 `data`

```json
{
  "tables": [
    { "code": "t-a1b2c3", "id": "tbjyhmp97n", "name": "3号桌", "status": "idle" },
    { "code": "t-d4e5f6", "id": "tboq48dtpe", "name": "4号桌", "status": "dining" }
  ]
}
```

| 字段 | 说明 |
| --- | --- |
| tables[].code | 桌台编码，选桌进入即 `/t/{code}`，等价扫该桌二维码 |
| tables[].status | `idle` 空闲 / `dining` 有人用餐 |

## 接口：当前会话信息

`GET /api/v1/session-context` 必须携带桌台会话，返回 `{table, store}` 的当前数据，包括桌台启用状态。重生成二维码不会撤销已有会话；旧码不能新建会话。

## 接口：桌台 + 门店信息

| 方法 | GET | 路径 | /api/v1/tables/{tableCode} | 鉴权 | 无 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述
扫码落地页第一跳：先确认桌台有效，再展示「门店名 · 桌号」。与 `POST /sessions` 的差别是**不建会话**，可用于落地页快速失败（贴错二维码时立刻提示）。

### 响应 `data`

```json
{
  "table": { "id": "tb0a1b2c3", "name": "3号桌", "status": "free", "tableCode": "t-a1b2c3", "seats": 4, "enabled": true, "openOrderCount": 0 },
  "store": { "id": "s01", "name": "XX 烧烤", "announcement": "今日推荐：香菜牛肉 / 掌中宝 / 烤韭菜；本店支持线下收款", "themeColor": "#ff6b35", "defaultDiners": 2, "paymentMode": "offline", "open": true }
}
```

### 错误码

| code | 场景 |
| --- | --- |
| 4041 | 桌台码无效 |
| 1003 | 桌台已停用 |

## 接口：获取菜单

| 方法 | GET | 路径 | /api/v1/menu | 鉴权 | 无（只读） | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述
返回当前门店**上架**菜单：分类 + 菜品（含售罄标记与实时价格）。已下架（`off`）菜品不返回；售罄（`soldout`）返回但带 `soldOut: true`，前端置灰不可加购。

携带桌台会话 `Authorization: Bearer <tableToken>` 时返回该会话所属门店的菜单；无凭据时兼容旧客户端，返回首个非测试门店菜单。无效或过期的会话凭据按会话错误处理，不能回退到其他门店。

### 请求参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| q | string | 否 | 关键词，匹配菜名与描述（前端也可本地过滤，RPC 口径一致） |

### 响应 `data`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| store | object | 门店对象（含 `themeColor`，用于顾客端主题色） |
| categories[] | array | `{ id, name, sort, enabled, dishes[] }` |
| dishes[] | array | 菜品对象（见下） |

菜品对象：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | string | 菜品 ID |
| name | string | 名称 |
| price | number | 单价（分） |
| image | string | 图片 URL，空串表示无图（前端用占位） |
| description | string | 描述 |
| monthlySales | number | 月销量（下单实时累加） |
| status | string | `on` / `soldout`（`off` 不会出现在顾客菜单） |
| soldOut | boolean | `status == 'soldout'` 的便捷字段 |
| categoryId | string | 所属分类 |
| specs | array? | 规格组（`groupId/name/required/options[]`，`options[].priceDelta` 整数分）；无规格菜品不下发 |
| skus | array? | 可售组合（`skuId/optionIds/price`）；下单 `items[].skuId` 必须取自此列表 |

```json
{
  "store": { "id": "s01", "name": "XX 烧烤", "themeColor": "#ff6b35", "paymentMode": "offline", "open": true },
  "categories": [
    {
      "id": "c01", "name": "牛羊猪肉串", "sort": 1, "enabled": true,
      "dishes": [
        { "id": "d3001", "name": "香菜牛肉", "price": 500, "image": "/images/menu/beef1.jpg", "description": "牛肉卷香菜，招牌", "monthlySales": 512, "status": "on", "soldOut": false, "categoryId": "c01", "specs": [{ "groupId": "sg-spicy", "name": "辣度", "required": true, "options": [{ "id": "op-bland", "name": "不辣", "priceDelta": 0 }, { "id": "op-mid", "name": "微辣", "priceDelta": 0 }, { "id": "op-hot", "name": "中辣", "priceDelta": 0 }] }], "skus": [{ "skuId": "d3001-bland", "optionIds": ["op-bland"], "price": 500 }] }
      ]
    }
  ]
}
```

### 说明与边界

- 菜单、会话上下文和桌台列表响应均设置 `Cache-Control: no-store`，避免缓存复用旧数据；页面显示时延仍取决于刷新周期与网络，须按跨端规格验收；
- 启用分类下无菜品时仍返回该分类（顾客端按内容过滤空分类）；停用分类及其菜品不返回，旧购物车下单会拒绝；分类被删除但菜品遗留时，服务端兜底返回 `id=uncategorized` 的「其他」分类；
- 顾客端不展示 `off` 菜品，但**购物车可能残留**已下架菜品 → 下单时服务端统一按 `1001` 拦截并提示（FR-W06 / US-W004）。

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 初版（对应接口草案 §3.2 / §3.3 落地，补充 `q` 搜索与兜底分类） | — |
| 2026-11-06 | 新增 `GET /api/v1/tables` 选桌列表（2026-11-02 选桌需求落地后端）；示例换烧烤演示数据集（XX 烧烤 / d3001 起，ADR-0004 D8）；菜品字段表补 `specs` / `skus` | ADR-0004 实施（ZCode） |

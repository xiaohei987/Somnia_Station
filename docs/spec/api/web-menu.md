# 菜单

> 来源：[接口草案 §3.3 / §4.3](../../prd/prd-api-draft.md)。顾客端菜单为**只读**：只返回当前门店**上架**菜品（含售罄标记与规格组），实时反映商家维护结果（改价 / 售罄 / 规格配置 / 上下架 ≤ 10s 生效，商家端 FR-M08 / FR-M17 保证）。

## 接口：获取顾客菜单

| 方法 | GET | 路径 | /api/v1/menu | 鉴权 | 顾客（tableToken），无凭据兼容只读 | 状态 | 已实现（后端已落地并联调核销 2026-11-06） |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

获取当前门店完整菜单：分类 + 菜品（图片、名称、价格、月销、售罄状态）。客户端一次性拉取后本地组织展示与搜索（F-W002 / F-W004）。菜单规模约束：50 菜品内（总体 PRD §7），无分页。

携带当前桌台会话时后端返回该会话所属门店菜单；详见[后端正式接口](backend-menu.md)。

调用时机：进入菜单页首拉；下拉刷新 / 售罄状态同步刷新（F-W003 / F-W006）。

### 请求

无路径参数、无 Query。

### 响应

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| categories | array | 分类列表，按 `sort` 升序 |
| categories[].id | string | 分类 ID |
| categories[].name | string | 分类名 |
| categories[].sort | integer | 排序号 |
| categories[].dishes | array | 该分类下**上架**菜品 |
| categories[].dishes[].id | string | 菜品 ID（下单时作为 dishId） |
| categories[].dishes[].name | string | 菜品名 |
| categories[].dishes[].price | integer | 单价，**整数（分）**，全链路禁止浮点 |
| categories[].dishes[].image | string | 图片 URL（可为空，客户端用占位图） |
| categories[].dishes[].description | string | 描述（可为空） |
| categories[].dishes[].monthlySales | integer | 月销量（是否返回待评审确认） |
| categories[].dishes[].status | string | `on` 在售 / `soldout` 售罄（`off` 已下架**不出现**在此接口） |
| categories[].dishes[].specs | array \| null | 规格组列表（多规格）；`null` / 缺省 / 空数组表示**无规格菜品** |
| categories[].dishes[].specs[].groupId | string | 规格组 ID |
| categories[].dishes[].specs[].name | string | 规格组名（如「辣度」「份量」） |
| categories[].dishes[].specs[].required | boolean | 是否必选：`true` 时顾客必须选定才能加购（F-W014） |
| categories[].dishes[].specs[].options[].id | string | 选项 ID |
| categories[].dishes[].specs[].options[].name | string | 选项名（如「中辣」「大份」） |
| categories[].dishes[].specs[].options[].priceDelta | integer | 差价，**整数（分）**，可为 0；实际单价 = 基准价 `price` + Σ(所选选项差价) |
| categories[].dishes[].skus | array \| null | 该菜品当前**可售**的规格组合（销售单元）列表；无规格菜品为 `null` / 缺省；不可售组合**不返回**（客户端面板中对应选项组合置灰不可选） |
| categories[].dishes[].skus[].skuId | string | 销售单元 ID，下单时作为 `items[].skuId` 传给下单接口 |
| categories[].dishes[].skus[].optionIds | array | 该组合包含的选项 ID 列表（客户端据此将所选规格映射到 `skuId`） |
| categories[].dishes[].skus[].price | integer | 该组合实际单价（基准价 + Σ差价），**整数（分）**，服务端计算 |

```json
{
  "categories": [
    {
      "id": "c01",
      "name": "牛羊猪肉串",
      "sort": 1,
      "dishes": [
        {
          "id": "d3001",
          "name": "香菜牛肉",
          "price": 500,
          "image": "/images/menu/beef1.jpg",
          "description": "牛肉卷香菜，招牌",
          "monthlySales": 512,
          "status": "on",
          "specs": [
            {
              "groupId": "sg-spicy", "name": "辣度", "required": true,
              "options": [
                { "id": "op-bland", "name": "不辣", "priceDelta": 0 },
                { "id": "op-mid", "name": "微辣", "priceDelta": 0 },
                { "id": "op-hot", "name": "中辣", "priceDelta": 0 }
              ]
            }
          ],
          "skus": [
            { "skuId": "d3001-bland", "optionIds": ["op-bland"], "price": 500 },
            { "skuId": "d3001-mid", "optionIds": ["op-mid"], "price": 500 },
            { "skuId": "d3001-hot", "optionIds": ["op-hot"], "price": 500 }
          ]
        },
        {
          "id": "d3032",
          "name": "干鱿鱼",
          "price": 1500,
          "image": "/images/menu/squid3.jpg",
          "description": "整条烤制",
          "monthlySales": 96,
          "status": "soldout"
        }
      ]
    }
  ]
}
```

> 多规格示例：演示集辣度组零差价，任一组合实际单价 = 基准价（500 分）。售罄样例（干鱿鱼 d3032）保留在列表中并整卡置灰（F-W003），图片全部为本地图（`/images/menu/…`，随构建产物同源提供；原外链图床因防盗链与 CORS 已于 2026-11-07 全部内化，见 changes/backend.md），加载失败自动回退占位图。

### 约定（待评审确认项）

- 售罄菜品保留在列表中（置灰展示，F-W003），仅 `off` 状态被过滤；
- 售罄 / 价格变更的**生效时延 ≤ 10s** 由商家端维护链路保证；顾客端进入 / 刷新菜单时读到最新数据即可，v1 不要求菜单长连接推送；
- **多规格契约补全**：接口草案 §4.3 仅定义了 `specs` 规格组结构，未含 `skuId` 的来源，顾客端无法自行推导；本文档新增 `skus`（可售组合 + 组合单价）字段以闭环下单请求的 `skuId`（供评审；若评审改为「客户端传选项 ID 列表、由服务端推导 sku」，需同步修改 [下单接口](web-order.md) 请求定义）；
- SKU 级独立售罄（同一菜品部分组合售罄）以「组合不返回 = 不可售」表达；若评审需要更细的售罄原因展示，再扩展字段。

### 错误码

| code | 场景 |
| --- | --- |
| 401x | 会话失效，需重建会话 |
| 500x | 服务器内部错误 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 依据接口草案 v0.1 拆分为顾客侧正式接口文档（草案状态） | ZCode（AI 代拟，待评审） |
| 2026-11-01 | 同步 PRD v0.2 多规格（M1）：新增 `specs` 规格组与 `skus` 可售组合（含 `skuId` / 组合单价）字段及示例，闭环下单请求的 `skuId` 来源 | F-W014 拆解；草案 §4.3 未定义 skuId 来源，本文档补全（待评审） | ZCode（AI 代拟，待评审） |

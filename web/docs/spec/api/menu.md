# 菜单

> 来源：[接口草案 §3.3 / §4.3](../../../../docs/prd/prd-api-draft.md)。顾客端菜单为**只读**：只返回当前门店**上架**菜品（含售罄标记），实时反映商家维护结果（改价 / 售罄 / 上下架 ≤ 10s 生效，商家端 FR-M08 保证）。

## 接口：获取顾客菜单

| 方法 | GET | 路径 | /api/v1/menu | 鉴权 | 顾客（tableToken） | 状态 | 草案 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述

获取当前门店完整菜单：分类 + 菜品（图片、名称、价格、月销、售罄状态）。客户端一次性拉取后本地组织展示与搜索（F-W002 / F-W004）。菜单规模约束：50 菜品内（总体 PRD §7），无分页。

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

### 约定（待评审确认项）

- 售罄菜品保留在列表中（置灰展示，F-W003），仅 `off` 状态被过滤；
- 售罄 / 价格变更的**生效时延 ≤ 10s** 由商家端维护链路保证；顾客端进入 / 刷新菜单时读到最新数据即可，v1 不要求菜单长连接推送。

### 错误码

| code | 场景 |
| --- | --- |
| 401x | 会话失效，需重建会话 |
| 500x | 服务器内部错误 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 依据接口草案 v0.1 拆分为顾客侧正式接口文档（草案状态） | ZCode（AI 代拟，待评审） |

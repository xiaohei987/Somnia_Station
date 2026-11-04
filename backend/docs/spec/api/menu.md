# 菜单与桌台（顾客端只读）

上游：顾客端 US-W002 / US-W003 / FR-W02~W05；实时性要求 FR-W03、M 端 FR-M08（改动 ≤10s 生效）。

## 接口：桌台 + 门店信息

| 方法 | GET | 路径 | /api/v1/tables/{tableCode} | 鉴权 | 无 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 描述
扫码落地页第一跳：先确认桌台有效，再展示「门店名 · 桌号」。与 `POST /sessions` 的差别是**不建会话**，可用于落地页快速失败（贴错二维码时立刻提示）。

### 响应 `data`

```json
{
  "table": { "id": "tb0a1b2c3", "name": "3号桌", "status": "free", "tableCode": "t-a1b2c3", "seats": 4, "enabled": true, "openOrderCount": 0 },
  "store": { "id": "s01", "name": "和风小馆（演示店）", "announcement": "…", "themeColor": "#ff6b35", "defaultDiners": 2, "paymentMode": "offline", "open": true }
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

```json
{
  "store": { "id": "s01", "name": "和风小馆（演示店）", "themeColor": "#ff6b35", "paymentMode": "offline", "open": true },
  "categories": [
    {
      "id": "c01", "name": "招牌推荐", "sort": 1, "enabled": true,
      "dishes": [
        { "id": "d1001", "name": "水煮鱼", "price": 5800, "image": "", "description": "现杀草鱼，麻辣鲜香，两人份", "monthlySales": 321, "status": "on", "soldOut": false, "categoryId": "c01" }
      ]
    }
  ]
}
```

### 说明与边界

- 菜单不缓存（`Cache-Control: no-store` 由前端请求侧控制），保证 M 端改价/售罄 **下一次请求即生效**（远优于 PRD 的 10s 要求）；
- 分类下无菜品时仍返回该分类（顾客端按内容过滤空分类）；分类被删除但菜品遗留时，服务端兜底返回 `id=uncategorized` 的「其他」分类；
- 顾客端不展示 `off` 菜品，但**购物车可能残留**已下架菜品 → 下单时服务端统一按 `1001` 拦截并提示（FR-W06 / US-W004）。

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 初版（对应接口草案 §3.2 / §3.3 落地，补充 `q` 搜索与兜底分类） | — |

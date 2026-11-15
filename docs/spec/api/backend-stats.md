# 营业统计

上游：商家端 US-M007 / FR-M14；口径争议见 M-Q3（已按「收款确认口径」落地，见 ADR-0001 D7）。

三个接口均为商家登录即可（统一商家账号，ADR-0003；原「店长专属 + 4030」角色边界已随 FR-M15 实施移除）。

## 接口：今日概览

| 方法 | GET | 路径 | /api/v1/merchant/stats/summary?date= | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

### 请求参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| date | string | 否 | `YYYY-MM-DD`（门店时区），默认今天 |

### 响应 `data`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| date | string | 统计日期 |
| revenue | number | 营收（分）：已确认收款且未取消的订单金额之和 |
| orderCount | number | 当日订单总数（含已取消） |
| paidOrderCount | number | 计入营收的订单数 |
| completedCount | number | 已完成单量 |
| cancelledCount | number | 已取消单量 |
| avgTicket | number | 客单价（分）= revenue / paidOrderCount |
| caliber | string | 口径说明文案（直接展示给商家，避免口径误解） |

```json
{
  "date": "2026-11-01",
  "revenue": 57000,
  "orderCount": 4,
  "paidOrderCount": 4,
  "completedCount": 1,
  "cancelledCount": 0,
  "avgTicket": 14250,
  "caliber": "营收 = 已确认收款（线下模式接单即视为收款）且未取消的订单金额之和"
}
```

### 口径说明（必须与前端文案一致）

1. **线下模式**：顾客到台支付，商家在 App 点「接单」即视为确认收款 → 该单计入营收；
2. **在线模式（M2）**：以支付回调成功（`paidAt`）为准；
3. 已取消订单不计营收；`orderCount` 仍计入（反映当天实际来了多少单）；
4. 「今日」按订单创建时间在门店时区切日（默认 `UTC+8`），不是 UTC 切日。趋势和概览使用相同的收款及取消口径。

## 接口：菜品销量 TOP

| 方法 | GET | 路径 | /api/v1/merchant/stats/dishes/top?range=&limit= | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| range | string | `today`（默认）/ `7d` / `30d` |
| limit | number | 1~50，默认 10 |

响应 `data`：

```json
{
  "range": "today",
  "list": [ { "dishId": "d3001", "name": "香菜牛肉", "quantity": 5, "amount": 2500 } ]
}
```

只统计**未取消**订单的明细（按 `quantity` 降序），同一 `dishId` 在菜品改名前后的销量和金额合并；名称取查询范围内最近一笔未取消订单的菜名快照。销量相同时按 `dishId` 升序，已删除菜品也保留历史明细统计。

## 接口：营收趋势

| 方法 | GET | 路径 | /api/v1/merchant/stats/revenue?from=&to= | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| from | string | `YYYY-MM-DD`，默认 6 天前；不能晚于 `to` |
| to | string | `YYYY-MM-DD`，默认今天 |

响应 `data`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| from / to | string | 实际查询区间 |
| series[] | array | `{ date, revenue, orderCount, cancelledCount }`，按日期升序，**只含有数据的日期** |
| totalRevenue / totalOrders | number | 区间合计 |

```json
{
  "from": "2026-10-26",
  "to": "2026-11-01",
  "series": [ { "date": "2026-11-01", "revenue": 57000, "orderCount": 4, "cancelledCount": 0 } ],
  "totalRevenue": 57000,
  "totalOrders": 4
}
```

前端若需连续 7 天柱状图，请自行把缺失日期补 0（后端只返回有数据的桶，避免误判「没数据 = 0 营收」与「查询失败」）。

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-07 | [变更 011](../../changes/app/011-移除店员角色统一商家权限.md)：统计接口鉴权放宽为登录商家即可（原「店长专属 + 4030」随统一商家账号角色边界移除） | xiaohei987（需求），ZCode 实施 |
| 2026-11-06 | 销量排行按菜品 ID 合并改名前后明细，并明确展示名称与同销量排序 | Codex |
| 2026-11-01 | 初版；确认营收口径为「收款确认」，切日按门店时区 | — |

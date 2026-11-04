# 后端数据模型（SQLite）

物理实现：`app/backend/somnia/db.py`。所有表带 `store_id`，v1 只用一条门店记录（总体 PRD Q7：单店设计、模型预留多门店）。

设计约定：
- 主键字符串（可读前缀：`s01` 门店、`st******` 员工、`tb********` 桌台、`c*****` 分类、`d******` 菜品、`o**********` 订单、`ts_` 桌台会话、`sc********` 呼叫）；
- 时间一律 `TEXT` 存 ISO8601 UTC（便于跨库迁移 String 比较与索引）；营业时间/统计切日按门店时区换算；
- 金额一律 `INTEGER`（分）；
- 订单明细快照菜名与单价，菜品后续改价/删除不影响历史对账。

## 实体关系

```
stores 1─┬─ staff            （登录与角色）
         ├─ dining_tables 1─┬─ table_sessions 1─┬─ orders 1─┬─ order_items
         │                  │                   │           └─ order_status_logs
         │                  └─ service_calls    │
         ├─ categories 1── dishes              │
         └─ events / usage_logs ───────────────┘
```

## 表定义

### stores 门店
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | TEXT PK | 门店 ID（`s01`） |
| name / announcement | TEXT | 门店名、公告（顾客端顶部） |
| open_time / close_time | TEXT | `HH:MM`，支持跨零点 |
| theme_color | TEXT | 顾客端主题色 |
| default_diners | INTEGER | 默认就餐人数 |
| payment_mode | TEXT | `offline` / `online` |
| phone / address | TEXT | 联系方式 |
| created_at / updated_at | TEXT | ISO8601 UTC |

### staff 员工
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | TEXT PK | — |
| store_id | TEXT | 所属门店 |
| username | TEXT UNIQUE | 登录账号 |
| password_hash | TEXT | `pbkdf2_sha256$迭代$盐$摘要` |
| display_name | TEXT | 展示名 |
| role | TEXT | `staff` 店员 / `manager` 店长 |
| active | INTEGER | 0 停用（token 随即失效） |

### dining_tables 桌台
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | TEXT PK | — |
| name | TEXT | 桌号（同店唯一，业务层校验 → `1004`） |
| table_code | TEXT UNIQUE | 二维码编码值；重新生成会换值使旧码失效 |
| seats | INTEGER | 座位数 |
| status | TEXT | `free` 空闲 / `dining` 就餐中 |
| enabled | INTEGER | 0 停用（软删除） |
| sort | INTEGER | 展示顺序 |

### categories 分类 / dishes 菜品
| dishes 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | TEXT PK | `d1001` 等 |
| category_id | TEXT | 所属分类 |
| name / description / image | TEXT | 展示信息；`image` 为空串表示无图 |
| price_cents | INTEGER | 单价（分） |
| status | TEXT | `on` 上架 / `soldout` 售罄 / `off` 下架 |
| monthly_sales | INTEGER | 月销量，下单时实时累加（展示口径，非财务口径） |
| sort | INTEGER | 展示顺序 |

### table_sessions 桌台会话
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | TEXT PK | `ts_xxx` |
| token | TEXT UNIQUE | `tableToken`（顾客端 Bearer） |
| store_id / table_id | TEXT | 绑定门店与桌台 |
| device_json | TEXT | 设备信息（UA 等），排查用 |
| created_at / expires_at / last_seen_at | TEXT | 默认 4 小时有效，每次请求刷新 `last_seen_at` |
| revoked | INTEGER | 预留强制失效（换桌/清场时可吊销） |

### orders 订单
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | TEXT PK | 内部 ID |
| no | TEXT UNIQUE | 订单号 `o` + 本地日期 + 3 位当日序号 |
| store_id / table_id / table_session_id | TEXT | 归属与来源会话 |
| status | TEXT | `pending_pay` / `pending_accept` / `cooking` / `completed` / `cancelled` |
| diners / note | INTEGER / TEXT | 就餐人数、整单备注 |
| total_cents / item_count | INTEGER | 服务端计算的合计与件数 |
| reject_reason | TEXT | 拒单原因 |
| client_order_no | TEXT | 客户端幂等键；与 `table_session_id` 组成唯一索引（仅非空时生效） |
| created_at / paid_at / accepted_at / completed_at / cancelled_at / updated_at | TEXT | 全流程时间戳留痕（PRD §7 数据要求） |
| accepted_by | TEXT | 接单员工 ID |

索引：`(store_id, status, created_at)`、`table_id`、唯一 `(table_session_id, client_order_no) WHERE client_order_no <> ''`。

### order_items 订单明细
`order_id / dish_id / name / price_cents / quantity / subtotal_cents / note` —— **菜名与单价快照**。

### order_status_logs 状态轨迹
`order_id / from_status / to_status / operator（员工 ID 或 customer/system）/ reason / at`，对应顾客端「进度」时间线。

### service_calls 呼叫服务
`id / store_id / table_id / session_id / kind（service|bill|water）/ status（pending|resolved）/ note / created_at / resolved_at`。

### events 事件流（商家端轮询/推送数据源）
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | INTEGER PK AUTOINCREMENT | 作为 `since` 游标，天然单调 |
| store_id | TEXT | 按门店隔离 |
| type | TEXT | `order.created` / `order.status` / `service_call.created` |
| order_id | TEXT | 关联订单（可为空） |
| payload_json | TEXT | 前端提醒所需的最小信息（桌名、单号、金额、状态） |
| created_at | TEXT | — |

### usage_logs 埋点
`store_id / table_id / event（scan|submit_order）/ payload / created_at` —— 对应顾客端 PRD §7「v1 仅记录到后端日志」。用于分析「扫码→下单」转化，不是业务数据。

## 数据生命周期与备份

- 订单与明细：永久保留（v1 无归档策略）；单店日单量数百，一年也就十几万行，SQLite 无压力；
- 会话与事件：`table_sessions` 可定期清理过期行；`events` 保留最近 30 天（轮询用不到更早的）；
- 备份：停服冷备直接复制 `app/backend/data/somnia.db`（WAL 模式请一并复制 `-wal`、`-shm`，或用 `sqlite3 somnia.db ".backup backup.db"` 热备）；
- 迁移到 MySQL/PostgreSQL：表结构已按兼容方式设计；需把 `status/role` 等文本列显式建索引，`payload_json` 保留 TEXT 即可。

## 常见改动的正确姿势

| 需求 | 改动点 |
| --- | --- |
| 加「菜品多规格」 | 新增 `dish_skus` 表（`dish_id, name, price_delta_cents`），`order_items` 增加 `sku_id`、快照 `sku_name`；接口 `POST /orders` 的 items 增加 `skuId` |
| 加「会员/顾客账号」 | 新增 `customers`，`orders.customer_id` 可空；桌台会话改为可选绑定会员 |
| 多门店 | 门店选择进登录返回；所有"当前门店"查询由 `staff.store_id` / `table.store_id` 自带，无需改 SQL |
| 分账/支付回调 | 新增 `payments` 表（`order_id, channel, trade_no, amount, status, raw`），`paid_at` 由回调写入 |

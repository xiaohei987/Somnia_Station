# 后端数据模型（SQLite）

物理实现：`app/backend/somnia/db.py`。经营门店之外还初始化一条独立测试门店 `somnia_isolated_test_store`；测试员 `staff` 记录绑定该门店，以门店 ID 识别测试身份，`staff` 表结构不变。业务实体通过所属门店区分，测试门店不得使用真实收款接口。

`tester_operations` 按请求编号保存测试工具动作及结果，用于恢复响应丢失和避免重复写入；测试数据重置保留这些记录。

设计约定：
- 主键字符串（可读前缀：`s01` 门店、`st******` 员工、`tb********` 桌台、`c*****` 分类、`d******` 菜品、`o**********` 订单、`ts_` 桌台会话、`sc********` 呼叫）；
- 时间一律 `TEXT` 存 ISO8601 UTC（便于跨库迁移 String 比较与索引）；统计切日按门店时区换算；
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
| open_time / close_time | TEXT | 旧客户端兼容字段，不参与营业状态判断 |
| is_open | INTEGER | 手动上下线状态（0/1）；新门店默认 1，旧门店升级时按原时段和升级时刻计算一次 |
| theme_color | TEXT | 顾客端主题色 |
| default_diners | INTEGER | 默认就餐人数 |
| payment_mode | TEXT | `offline` / `online` / `vmq`（隔离试点） |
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
| role | TEXT | 历史遗留：统一商家账号恒为 `manager`（ADR-0003）；旧库可能存在已停用的 `staff` 行（审计保留） |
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

> 删除策略（[变更 012](changes/app/012-桌台物理删除.md)）：DELETE 对桌台无条件物理删除（`table_sessions` 随桌清理，`usage_logs` 保留审计引用，桌台码释放可复用）；删除前把桌名回填到 `orders.table_name` / `service_calls.table_name` 快照，序列化时桌台行存在优先实时、已删回退快照，历史展示不受影响。

### categories 分类 / dishes 菜品
| dishes 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | TEXT PK | `d3001` 等 |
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
| table_name | TEXT | 下单时桌名快照；桌台被物理删除后历史展示回退此字段（[变更 012](changes/app/012-桌台物理删除.md)） |
| status | TEXT | `pending_pay` / `pending_accept` / `cooking` / `completed` / `cancelled` |
| diners / note | INTEGER / TEXT | 就餐人数、整单备注 |
| total_cents / item_count | INTEGER | 服务端计算的合计与件数 |
| reject_reason | TEXT | 拒单原因 |
| client_order_no | TEXT | 客户端幂等键；与 `table_session_id` 组成唯一索引（仅非空时生效） |
| created_at / paid_at / accepted_at / completed_at / cancelled_at / updated_at | TEXT | 全流程时间戳留痕（PRD §7 数据要求） |
| accepted_by | TEXT | 接单员工 ID |
| customer_cleared_at | TEXT | 顾客端清空标记（2026-11-12）：手动释放时对本桌全部订单写入，结算到账仅对快照订单写入；顾客 `GET /orders` 过滤该标记（订单页清空不留记录），商家端记录与统计不受影响 |

索引：`(store_id, status, created_at)`、`table_id`、唯一 `(table_session_id, client_order_no) WHERE client_order_no <> ''`。

`payment_origin` 是下单时固定的收款归属：`legacy` 保持既有收款行为，`vmq` 为新模式的堂食单。升级时已有订单统一标记 `legacy`，不修改 `paid_at`；切换模式不改变已有订单的归属。Vmq 模式仅供隔离账号试点。

### 桌台结算内部表（试点）

- `table_checkouts` 持久化门店、桌台、顾客会话、呼叫、收款账号、渠道、整数分合计、状态和确认来源。同一会话未完成结算唯一；`amount_reserved=1` 时，同账号、渠道、金额唯一。人工确认后保留金额占用，直到外部风险得到处理。桌台页直发结算（[F-M014](../features/app/f-m014-table-settlement-entry.md)）不关联结账呼叫：`call_id` 存空串哨兵，该桌结清时按门店和桌台处理待处理结账呼叫。
- `checkout_orders` 保存订单号、金额及明细快照；`locked=1` 时同一订单只能属于一个结算，阻止取消或拒单。
- `checkout_audit` 记录创建及确认操作人、时间和原因；`checkout_incidents` 记录异常类型及去除签名的回调字段，供后续核对。
- `vmq_settings` 保存门店 Vmq 服务、回调地址、账号标识、服务端通信密钥及渠道验证标志和收款码摘要；接口从不回显密钥，数据库和备份须限制访问。保存收款码时同步留存上传的静态码图片（`wechat_image` / `alipay_image` BLOB，单张 ≤2 MB），供桌台直发结算的 `code-image` 接口展示。
- `vmq_configuration_guard` 在同步过程中持久化门店锁；写入结果未知或进程崩溃时保留，必须先停服核对远端后由部署方恢复。渠道验证位先清零，禁止未核验渠道建单。
- `retired_payment_accounts` 保留商家已核对并隔离停用的收款账号及渠道、操作人、时间与原因；同一账号标识和渠道不可重新发起结算。

### order_items 订单明细
`order_id / dish_id / name / price_cents / quantity / subtotal_cents / note` —— **菜名与单价快照**。

### order_status_logs 状态轨迹
`order_id / from_status / to_status / operator（员工 ID 或 customer/system）/ reason / at`，对应顾客端「进度」时间线。

### service_calls 呼叫服务
`id / store_id / table_id / table_name（呼叫时桌名快照，桌台删除后历史展示用）/ session_id / kind（service|bill|water）/ status（pending|resolved）/ note / created_at / resolved_at`。`checkout_required` 固定标记须通过结算处理的呼叫，模式切换不能绕过该限制。

### events 事件流（商家端轮询/推送数据源）
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | INTEGER PK AUTOINCREMENT | 作为 `since` 游标，天然单调 |
| store_id | TEXT | 按门店隔离 |
| type | TEXT | `order.created` / `order.status` / `service_call.created` / `checkout.paid`（结算确认到账，载荷含结算单号、桌台、整数分金额与确认来源） |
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


### 内置监听设备与事件

`payment_listener_devices` 每门店最多一个授权设备，保存设备标识、令牌 SHA-256、授权人和最近心跳；`payment_listener_pair_codes` 保存旧客户端一次性配对码摘要与过期时间；自动授权会清除未使用的配对码；`payment_listener_audit` 保存授权操作。`payment_listener_clock` 持久化上游投递时间戳，避免同毫秒事件被 Vmq 判为重复；`payment_listener_events` 以门店、设备及事件 ID 唯一约束去重，状态为 `received`、`sending`、`forwarded` 或 `review`；`payment_listener_resolutions` 保存人工核对结果。金额为整数分；不保存通知正文及付款人信息。用户于 2026-11-06 确认事件、核对及审计记录暂定长期保留、不自动删除；以后调整须先评估离线重传、去重与对账影响。

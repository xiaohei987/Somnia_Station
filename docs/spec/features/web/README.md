# 顾客端 · 功能文档（Spec · Features）

本目录存放顾客端 Web 的**功能规格文档**：把 PRD 的用户故事 / 功能需求拆解为可开发、可验收的功能条目。

## 来源与当前状态

> 桌台、菜单及跨端业务数据的一致性新要求与待验收事项见[跨端联调规格](../../integration/store-data-consistency.md)；下列已实现状态和历史联调结果不包含该规格的新增要求。

- 上游：[顾客端 PRD](../../../../docs/prd/prd-web-client.md)（总体背景见 [总体 PRD](../../../../docs/prd/prd-overview.md)）
- 当前状态：**已实现（基于 PRD v0.2，2026-11-01）** —— FR-W01 ~ FR-W15 全部实现于 `web/` Flutter 工程，扫码入口为 Flutter Web 构建由后端同源托管（ADR-0004）；两端联调清单 A–E 已于 2026-11-06 执行核销（见 [两端联调清单](../../integration/README.md) 执行记录）；文档评审状态由「草案」转「已实现」，个别文档内 open question 仍以正文标注为准
- **2026-11-10 验收核销**：F-W001 ~ F-W015 全部验收标准逐条核销（勾选），逐条证据见各功能文档 §4「验收证据」块。回归基线：后端 `pytest tests/test_*.py` 134 passed / 2 skipped / 3 subtests，`flutter analyze` 无问题、`flutter test` 98 项全绿（本轮新增分类联动/加载态与会话错误页测试），扫码到菜单首屏本机无头探测 2.36s ≤ 3s；真机扫码与普通 4G 真机计时仍为现场人工项（沿用联调清单口径）
- PRD v0.2（多规格 / 打包自取）已于 2026-11-01 合并（原 `docs/multi-spec-takeaway` 分支），F-W014 / F-W015 已实现并核销

## 功能文档索引

| 编号 | 功能 | 文档 | 状态 |
| --- | --- | --- | --- |
| F-W001 | 扫码进入点餐页 | [f-w001-scan-enter.md](f-w001-scan-enter.md) | 已实现（Flutter Web 同源托管，联调 A1–A5 核销 2026-11-06） |
| F-W002 | 菜单分类展示与联动 | [f-w002-menu-categories.md](f-w002-menu-categories.md) | 已实现（联调 B1 核销） |
| F-W003 | 菜品卡片展示与售罄置灰 | [f-w003-dish-card.md](f-w003-dish-card.md) | 已实现（联调 B1/B2/C5 核销） |
| F-W004 | 菜单搜索 | [f-w004-menu-search.md](f-w004-menu-search.md) | 已实现（widget 测试 + 接口测试） |
| F-W005 | 菜品详情 | [f-w005-dish-detail.md](f-w005-dish-detail.md) | 已实现（真实后端联调核销 2026-11-06） |
| F-W006 | 购物车管理 | [f-w006-cart.md](f-w006-cart.md) | 已实现（联调 B5/B6 核销） |
| F-W007 | 下单确认页 | [f-w007-order-confirm.md](f-w007-order-confirm.md) | 已实现（联调 B7 核销） |
| F-W008 | 提交订单 | [f-w008-order-submit.md](f-w008-order-submit.md) | 已实现（联调 B8/D3 核销） |
| F-W009 | 订单状态页（轮询刷新） | [f-w009-order-status.md](f-w009-order-status.md) | 已实现（接单/拒单/完成联动核销 2026-11-06） |
| F-W010 | 加菜（再点一些） | [f-w010-reorder.md](f-w010-reorder.md) | 已实现（联调 C4 核销） |
| F-W011 | 支付指引（MVP 线下收款） | [f-w011-payment-guide.md](f-w011-payment-guide.md) | 已实现（线下收款口径随 B8 核销） |
| F-W012 | 网络异常统一提示与重试 | [f-w012-network-error.md](f-w012-network-error.md) | 已实现（联调 D5 核销） |
| F-W013 | 呼叫服务（P1 / M2） | [f-w013-call-service.md](f-w013-call-service.md) | 已实现（联调 B10 核销） |
| F-W014 | 菜品规格选择（多规格，M1） | [f-w014-dish-specs.md](f-w014-dish-specs.md) | 已实现（联调 B4/D3 核销） |
| F-W015 | 打包自取下单（M2） | [f-w015-takeaway.md](f-w015-takeaway.md) | 已实现（接口/单测核销；浏览器端堂食链路已验，打包链路见 test_customer_takeaway） |

## 功能文档模板

````markdown
# F-Wxxx：<功能名>

| 上游需求 | US-Wxxx / FR-Wxx | 优先级 | P0 / P1 / P2 | 状态 | 草案 / 已确认 / 已实现 |
| --- | --- | --- | --- | --- | --- |

## 1. 功能描述
一段话说清楚：这是什么功能、给谁用、解决什么问题。

## 2. 交互流程
按步骤描述用户操作与系统响应（可用列表或 Mermaid 流程图）。

## 3. 规则与边界
- 输入校验规则
- 异常分支（网络失败、数据为空、并发/重复触发）
- 与其他功能的边界

## 4. 验收标准
- [ ] 可验证的条件（与 PRD 验收标准一致或更细）

## 5. 依赖
- 涉及接口：见 [接口文档](../../api)
- 依赖的其他功能 / 其他端配合
````

## 约定

- 编号规则：`F-W<三位序号>`，与 PRD 的 FR-Wxx 对应关系写在文档头；
- 文档状态流转：草案 → 已确认（评审后）→ 已实现；
- 修改功能文档必须登记 [变更文档](../../changes/web)。

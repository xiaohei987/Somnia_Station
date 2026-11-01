# 顾客端 · 功能文档（Spec · Features）

本目录存放顾客端 Web 的**功能规格文档**：把 PRD 的用户故事 / 功能需求拆解为可开发、可验收的功能条目。

## 来源与当前状态

- 上游：[顾客端 PRD](../../../../docs/prd/prd-web-client.md)（总体背景见 [总体 PRD](../../../../docs/prd/prd-overview.md)）
- 当前状态：**已拆解（基于 PRD v0.2，2026-11-01）** —— FR-W01 ~ FR-W15 已逐条拆解（F-W014 多规格为 M1、F-W015 打包自取为 M2），状态均为「草案」，待团队评审确认
- 评审通过后各文档状态改为「已确认」；总体 PRD Q1（支付）等开放问题拍板后增量更新对应文档
- PRD v0.2（多规格 / 打包自取）已于 2026-11-01 合并（原 `docs/multi-spec-takeaway` 分支），F-W014 / F-W015 已增量拆解并同步受影响文档

## 功能文档索引

| 编号 | 功能 | 文档 | 状态 |
| --- | --- | --- | --- |
| F-W001 | 扫码进入点餐页 | [f-w001-scan-enter.md](f-w001-scan-enter.md) | 草案 |
| F-W002 | 菜单分类展示与联动 | [f-w002-menu-categories.md](f-w002-menu-categories.md) | 草案 |
| F-W003 | 菜品卡片展示与售罄置灰 | [f-w003-dish-card.md](f-w003-dish-card.md) | 草案 |
| F-W004 | 菜单搜索 | [f-w004-menu-search.md](f-w004-menu-search.md) | 草案 |
| F-W005 | 菜品详情 | [f-w005-dish-detail.md](f-w005-dish-detail.md) | 草案 |
| F-W006 | 购物车管理 | [f-w006-cart.md](f-w006-cart.md) | 草案 |
| F-W007 | 下单确认页 | [f-w007-order-confirm.md](f-w007-order-confirm.md) | 草案 |
| F-W008 | 提交订单 | [f-w008-order-submit.md](f-w008-order-submit.md) | 草案 |
| F-W009 | 订单状态页（轮询刷新） | [f-w009-order-status.md](f-w009-order-status.md) | 草案 |
| F-W010 | 加菜（再点一些） | [f-w010-reorder.md](f-w010-reorder.md) | 草案 |
| F-W011 | 支付指引（MVP 线下收款） | [f-w011-payment-guide.md](f-w011-payment-guide.md) | 草案 |
| F-W012 | 网络异常统一提示与重试 | [f-w012-network-error.md](f-w012-network-error.md) | 草案 |
| F-W013 | 呼叫服务（P1 / M2） | [f-w013-call-service.md](f-w013-call-service.md) | 草案 |
| F-W014 | 菜品规格选择（多规格，M1） | [f-w014-dish-specs.md](f-w014-dish-specs.md) | 草案 |
| F-W015 | 打包自取下单（M2） | [f-w015-takeaway.md](f-w015-takeaway.md) | 草案 |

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
- 涉及接口：见 [接口文档](../api/)
- 依赖的其他功能 / 其他端配合
````

## 约定

- 编号规则：`F-W<三位序号>`，与 PRD 的 FR-Wxx 对应关系写在文档头；
- 文档状态流转：草案 → 已确认（评审后）→ 已实现；
- 修改功能文档必须登记 [变更文档](../changes.md)。

# 商家端 · 变更文档（Spec · Changes）

本目录存放商家端 App 文档的**变更登记**：记录 PRD 拆解件、功能文档、接口文档、ADR 的所有变更，保证团队信息同步。**凡修改即登记。**

## 登记规则

1. 谁改谁登记，先登记后合并（PR 内完成，不改代码时在提交前登记）；
2. 「变更内容」写清楚改了什么 + 为什么；「影响范围」写清楚波及哪些文档或功能；
3. 重大变更（影响接口契约、交互流程、状态机）需在团队群同步并 @ 相关成员评审。

## 变更详情文档

日常变更只需在下表登记；影响面大的变更（接口契约、状态机调整等）可在本目录另建详情文档 `2026-MM-DD-简述.md`，并在下表「变更内容」中链接到它。

## 变更记录

| 日期 | 变更内容 | 原因 | 影响范围 | 提出人 |
| --- | --- | --- | --- | --- |
| 2026-11-01 | 初始化文档体系，创建本变更目录 | 仓库初始化 | 全部文档 | — |
| 2026-11-01 | PRD v0.2：菜品管理新增规格组配置（M1，FR-M17 / US-M004）；订单管理新增用餐方式与取餐号展示（M2，FR-M18 / US-M003）；对应总体 PRD 里程碑调整（M1 加多规格、M2 加打包自取） | 产品决策：多规格进 M1、打包自取进 M2 | prd-merchant-app.md、prd-overview.md、prd-api-draft.md | xiaoheiyaya |
| 2026-11-01 | 后端正式接口文档落地（`app/backend/docs/spec/api/`），商家端可按契约开发。相关口径：接单即确认收款（线下模式 `paidAt`）、拒单必填原因（`1006` 状态冲突语义）、`GET /merchant/orders/events?since=` 事件轮询、`GET /merchant/orders/summary` 角标、二维码 `?base=` 覆盖与 PNG/SVG 直出、店长/店员服务端鉴权（`4030`） | 接口草案已实现为可联调服务（`app/backend/`） | 商家端 `spec/api/`、订单/菜品/桌台/门店/统计功能文档 | — |
| 2026-11-01 | 商家工作台 H5 参考实现已随后端提供（`app/backend/static/merchant/`，手机可用），可作为 Flutter App 的交互与验收参照 | Flutter 工程开始前先跑通真机接单流程 | 商家端交互验收标准、ADR-0001 D5（提醒机制）验证 | — |
| 2026-11-01 | 确认「出餐完成不自动释放桌台」，需商家显式「释放桌台」（结账离店） | 顾客可能加菜，出餐≠离店（PRD §4 主流程） | 桌台状态语义、US-M005 | — |
| 2026-11-04 | 合并 app 分支：变更文档采用 `changes/` 目录（本文件）作为唯一登记入口，app 分支在旧 `changes.md` 上的 3 条登记（后端接口文档落地 / H5 参考实现 / 桌台释放口径）并入本表，删除 `app/docs/spec/changes.md` | 恢复单一登记入口，消除 `changes.md` 与 `changes/` 并存的二义性 | README.md、本目录、app/docs/spec/changes.md（删除）、app/docs/spec/api/README.md | ZCode（AI 代拟，合并冲突处理） |
| 2026-11-04 | **目录重组**：app 分支合并进来的后端整体迁入 `app/backend/`，商家端目录下现含「后端代码 + 商家端文档」两部分；根 README 目录树/快速开始/产品组成表与 `.gitignore` 同步改路径，`app/docs/spec/api/README.md` 指向后端文档的链接深度调整；后端侧登记见 [app/backend/docs/spec/changes.md](../../../backend/docs/spec/changes.md) 2026-11-04 条目 | 维护人要求：app 分支合并产物应放在 `app/` 目录 | README.md、.gitignore、app/backend/**（整体迁入）、app/docs/spec/api/README.md | xiaohei987（用户指示）+ ZCode（执行） |

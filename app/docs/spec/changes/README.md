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
| 2026-11-04 | 新增商家端规格总览及 F-M001～F-M008 功能草案，覆盖 M1/M2、验收和后端缺口；补充客户端接口集成约定 | 将 PRD 拆为可评审、可联调的商家端规格 | app/docs/spec/、商家端及后端联调 | Codex（AI 代拟） |
| 2026-11-04 | 新增[商家登录反复过期修复方案](2026-11-04-修复商家登录反复过期.md)，提出会话续期、异常恢复和兼容迁移的验收标准 | 店员反馈反复登录，现有 token 固定到期且不能续期 | 商家 H5、Android WebView、后端认证与部署文档 | Codex（AI 代拟） |
| 2026-11-04 | 新增 [ADR-0002](../../adr/0002-merchant-ui-redesign.md) 和 [F-M009 前端改版规格](../features/f-m009-ui-redesign.md)，提出暖色专业视觉体系及页面、交互和验收要求（待评审） | 改善现有商家 App 的视觉一致性和接单体验 | Android 原生连接页、商家 H5、ADR 与功能规格索引 | Codex（AI 代拟） |
| 2026-11-04 | 商家 H5 订单页增加分页、详情和操作状态处理；待处理筛选使用服务端合并分页 | 避免超过一页时漏看订单，并在冲突或网络中断时提供实际状态 | F-M003、F-M009、商家订单接口与 H5 | Codex（AI 代拟） |
| 2026-11-04 | 商家 H5 增加桌台编辑、启停与更换桌台码，释放和停用前显示未完结订单并确认；按角色显示操作 | 降低误释放和旧二维码继续使用的风险 | F-M005、F-M009、商家 H5 | Codex（AI 代拟） |
| 2026-11-04 | 商家 H5 增加统计日期查询、错误恢复及设置表单校验；统一概览与趋势的收款统计口径 | 避免未收款订单计入营收，并让网络错误与空数据可区分 | F-M006、F-M007、F-M009、后端统计接口 | Codex（AI 代拟） |
| 2026-11-04 | 商家 H5 增加服务呼叫列表、前台提醒与处理；更新自取字段现状 | 让商家及时查看顾客呼叫并与其他设备同步处理状态 | F-M008、商家 H5 | Codex（AI 代拟） |
| 2026-11-04 | [商家登录反复过期修复](2026-11-04-修复商家登录反复过期.md)完成自动化端到端验收：后端单元/接口 18 项、H5 多标签浏览器（Web Locks 与 IndexedDB 回退两种实现）、Android 模拟器 WebView（登录/强杀重启/续期/在线离线退出）、同数据目录升级重启、`flutter test` 74 项全部通过；7 条验收标准逐条核验通过并附证据。`test_merchant_android_webview.py` 改为自启动被测应用（`pm clear` + 全限定名 Activity）；测试 APK 构建步骤记录于该详情文档（一次性临时签名，不入库）。遗留：用户现场复现记录与人工评审 | 变更文档状态由「实现中」推进为「自动化验收完成」 | 商家登录会话契约、`app/backend/tests/`、变更详情文档 | ZCode（AI 执行） |
| 2026-11-04 | **F-M009 前端改版实施**：商家 H5 重写为语义变量设计系统（暖色浅色、卡片 12px/控件 8px、≥44px 触控、焦点指示、`prefers-reduced-motion`、320px/768px+ 断点、SVG 图标替代结构性 emoji、弹层升级为对话框语义并支持 Esc/系统返回键优先关闭与焦点归还）；Android 原生连接页改用同一色板并加 ScrollView；`sw.js` 缓存升版。新增自动验收 `tests/test_merchant_ui_redesign.py`（实测对比度/触控/断点/可达性），全部浏览器套件与单测回归通过，MainActivity 经 android-34 `javac` 编译验证 | 完成功能目录目标：ADR-0002 方案落地，改善接单可读性与一致性 | F-M009、ADR-0002、`static/merchant/`、`static/sw.js`、`mobile/app/src/.../MainActivity.java`、`tests/test_merchant_ui_redesign.py` | ZCode（AI 代拟，用户目标指示） |
| 2026-11-04 | 规格文档与现实对齐：F-M009 状态改为已实施并附实施记录；ADR-0002 状态 Proposed → Accepted（按仓库目标实施，评审材料保留）；F-M004 与规格总览中「后端尚无规格契约」的过期表述更新为已实现现状（`somnia/specs.py`、顾客端规格选择、订单快照，见 `tests/test_customer_specs_browser.py`） | 规格文档应反映实际实现，避免误导后续评审 | f-m004-menu.md、f-m009-ui-redesign.md、spec/README.md、adr/0002、adr/README.md、features/README.md | ZCode（AI 代拟） |

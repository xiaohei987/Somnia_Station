# 顾客端 · 变更文档（Spec · Changes）

本目录存放顾客端 Web 文档的**变更登记**：记录 PRD 拆解件、功能文档、接口文档、ADR 的所有变更，保证团队信息同步。**凡修改即登记。**

## 登记规则

1. 谁改谁登记，先登记后合并（PR 内完成，不改代码时在提交前登记）；
2. 「变更内容」写清楚改了什么 + 为什么；「影响范围」写清楚波及哪些文档或功能；
3. 重大变更（影响接口契约、交互流程、状态机）需在团队群同步并 @ 相关成员评审。

## 变更详情文档

日常变更只需在下表登记；影响面大的变更（接口契约、状态机调整等）可在本目录另建详情文档 `2026-MM-DD-简述.md`，并在下表「变更内容」中链接到它。

## 变更记录

| 日期 | 变更内容 | 原因 | 影响范围 | 提出人 |
| --- | --- | --- | --- | --- |
| 2026-11-04 | 呼叫服务对齐后端正式实现：请求 `type` → `kind`（`service` / `bill` / `water`，缺省 `service`），响应 `callId`→`id`、`type`→`kind` 并补 `status`/`note`/`resolvedAt`，冷却错误码 `1006`→`1007`（后端 `E_COOLDOWN`，HTTP 429）；mock 同步；补齐 F-W008 的 1003 桌台停用提交失败 → 提示并引导重新扫码；订单状态页「连续失败」提示文案与轮询行为对齐（自动轮询不再停止） | 前端契约与后端 `app/backend` 正式实现保持一致，消除草案漂移；F-W008 / F-W009 验收口径补全 | [service-call.md](../api/service-call.md)、api/README.md 错误码表、web/lib（mock / checkout / service_call / order_confirm_page / order_status_page）、F-W008 / F-W009 / F-W013 | ZCode（AI 代拟） |
| 2026-11-04 | 会话续期请求增加 `previousToken`，保留原订单所属会话并校验桌台与吊销状态 | 支持 401 后无感恢复，防止重建后原订单不可访问 | 顾客会话接口、F-W001 / F-W009 / F-W012 | Codex |
| 2026-11-01 | 初始化文档体系，创建本变更目录 | 仓库初始化 | 全部文档 | — |
| 2026-11-01 | PRD v0.2：菜品多规格（辣度/份量，含差价）由非目标调整为 M1 需求，新增 US-W010 / FR-W14；打包自取（扫桌台码后在下单时选择）调整为 M2 需求，新增 US-W011 / FR-W15；更新非目标与开放问题 W-Q1 倾向 | 产品决策：两项能力进本版本 | prd-web-client.md、prd-overview.md、prd-api-draft.md | xiaoheiyaya |
| 2026-11-01 | 顾客端功能文档拆解：基于 PRD v0.1 新增 F-W001 ~ F-W013 共 13 篇（状态草案），并登记索引 | 流程约定「PRD 定稿 → 拆解 spec」；FR-W01 ~ FR-W13 逐条拆解 | web/docs/spec/features/（13 篇 + README 索引） | ZCode（AI 代拟，待评审） |
| 2026-11-01 | 顾客侧接口文档拆分：新增 session / table / menu / order / service-call 共 5 篇（状态草案），并登记索引 | 同上；接口契约以评审后的接口文档为准 | web/docs/spec/api/（5 篇 + README 索引） | ZCode（AI 代拟，待评审） |
| 2026-11-01 | ADR-0001 填入 D1~D5 建议结论（状态保持 Proposed）；新增 ADR-0002（订单状态刷新 = v1 轮询）、ADR-0003（桌台会话与鉴权处理） | 为技术选型评审提供讨论底稿，结论待团队评审确认 | web/docs/adr/（0001 修改 + 0002/0003 新建 + README 索引） | ZCode（AI 代拟，待评审） |
| 2026-11-01 | 根 README 进展清单与阅读顺序同步（顾客端 spec 拆解完成） | 同步仓库进展 | README.md | ZCode（AI 代拟，待评审） |
| 2026-11-01 | ADR-0001 / 0002 / 0003 状态由 Proposed 改为 **Accepted**（日期 2026-11-01，参与人：xiaohei987） | 维护人确认接受顾客端技术决策（0001 的 D5 渲染器保留「原型实测后定」跟进项） | web/docs/adr/（0001 / 0002 / 0003 + README 索引）、README.md | xiaohei987 |
| 2026-11-01 | 增量拆解 PRD v0.2 新增需求：新建 [F-W014 菜品规格选择（多规格，M1）](../features/f-w014-dish-specs.md) / [F-W015 打包自取下单（M2）](../features/f-w015-takeaway.md) 共 2 篇（状态草案）；同步更新 F-W002 / F-W003 / F-W005 / F-W006 / F-W007 / F-W008 / F-W009 / F-W010 / F-W011 / F-W012 共 10 篇（加购入口规格面板、购物车按 skuId 分行与规格价、确认页与状态页规格明细展示、diningType / 取餐号展示、1005 错误码处理等） | PRD v0.2 合并（多规格进 M1、打包自取进 M2）；spec 覆盖 FR-W01 ~ FR-W15 全部需求 | web/docs/spec/features/（2 篇新建 + 10 篇更新 + README 索引） | ZCode（AI 代拟，待评审） |
| 2026-11-01 | 顾客侧接口文档同步 PRD v0.2：[menu.md](../api/menu.md) 新增菜品 `specs` 规格组与 `skus` 可售组合（含 skuId / 组合单价）字段及示例；[order.md](../api/order.md) 下单请求新增 `items[].skuId` 与 `diningType`（M2），响应新增 `diningType` / `pickupNo`（仅打包单）/ 明细规格与规格实际单价，新增错误码 1005；[api/README.md](../api/README.md) 补顾客侧通用错误码汇总表 | 与功能文档拆解同步；草案 §4.3 未定义 skuId 来源，menu.md 以 `skus` 字段补全契约（待评审确认） | web/docs/spec/api/（menu.md、order.md、README.md） | ZCode（AI 代拟，待评审） |
| 2026-11-01 | 错误码冲突修正：[service-call.md](../api/service-call.md) 呼叫冷却中由 `1005` 改为 `1006`，[api/README.md](../api/README.md) 错误码总表同步 | PRD v0.2 已将 `1005` 定义为「所选规格失效」（order），呼叫冷却码顺延避免一码两义 | web/docs/spec/api/（service-call.md、README.md） | ZCode（AI 代拟，待评审） |
| 2026-11-01 | 顾客端工程实现：按 ADR-0001~0003 搭建 Flutter Web 工程，实现 F-W001~F-W015 全部功能（深链路由 / 分类联动菜单 / 搜索 / 详情 / 多规格面板 / 购物车 / 下单 / 订单轮询 / 支付指引 / 打包自取 / 呼叫服务 / 统一异常处理）；内置 mock 适配器（按接口文档契约模拟，含错误码与状态推进场景）与 25 个单元/widget 测试；`flutter analyze` 0 issue、`flutter test` 全绿、`flutter build web` 通过；实现的功能文档状态仍为「草案」（评审通过后改「已实现」） | M0 出口条件「spec 拆解完成」达成后进入编码；mock 模式使全流程可在无后端环境验收 | web/（新增 lib/、test/、pubspec.yaml、web/ 工程文件；功能文档状态未动）、根 README.md | ZCode（AI 代拟） |
| 2026-11-01 | 后端正式接口文档落地（`app/backend/docs/spec/api/`），顾客端可按契约开发。相关口径：线下支付模式（Q1）、加菜为独立订单（Q3）、下单幂等键 `clientOrderNo`、桌台码 URL `/t/{tableCode}`、统一错误码表 | 接口草案已实现为可联调服务（`app/backend/`），减少前端等待 | 顾客端 `spec/api/`、菜单/购物车/下单/订单状态功能文档 | — |
| 2026-11-01 | 顾客端 H5 参考实现已随后端提供（`app/backend/static/customer/`，手机可直接用），可作为 Flutter Web 的交互与验收参照 | Flutter 工程开始前先跑通真机流程 | 顾客端交互验收标准 | — |
| 2026-11-02 | **产品需求演进（用户指示）**：新增底部三 Tab 主壳——主页（点单）/ 餐桌号（桌台信息+呼叫）/ 订单（本桌订单列表）。影响：① `/` 由「无效桌台码错误页」改为无桌台主页（扫门店码/直接访问，引导扫桌台码），扫桌台码深链 `/t/{tableCode}` 直达该桌点单的行为不变（F-W001 / ADR-0003 D1）；② F-W010 中「v1 不做同桌订单聚合视图」的边界按用户要求调整为提供**本地记录版订单列表**（每桌存最近 20 单 ID，逐单调 GET /orders/{id}，未新增接口）；③ 菜单页「订单进度」chip 移除（入口收敛到订单 Tab） | 用户（产品负责人）口头需求：主页可扫码进入、底部含主页/餐桌号/订单三页 | web/lib（router / app_shell 新增 / menu_page 调整 / order_list_controller 新增 / local_store 订单 ID 记录）、F-W009 历史入口实现方式、F-W010 边界条款 | xiaohei987（用户需求）+ ZCode（实现） |
| 2026-11-02 | **接口契约变更 + 功能新增（用户指示）**：① [table.md](../api/table.md) 新增「获取桌台列表」接口 `GET /api/v1/tables`（门店公开、无鉴权，返回 code/id/name/status=idle|dining），mock 已同步实现（占用 = 静态演示 ∨ 存在进行中堂食单）；② 餐桌号 Tab 新增**选餐桌**功能：桌台网格显示有人（灰）/空闲（绿），点击空闲桌即入座点单（等价扫该桌码），有人桌不可选，当前桌高亮，可手动刷新；③ 三个全屏子页（菜品详情 / 下单确认 / 订单状态）AppBar 新增「主页」按钮（回主壳主页 Tab）。影响：F-W001 进入方式扩展（扫码 / 主页选桌二选一），原「table.status 是否对顾客暴露待评审」定为暴露（选桌需要） | 用户（产品负责人）口头需求：每页可回主页；餐桌号页可选桌并显示有人/没人 | web/docs/spec/api/table.md（新增接口）、web/lib（tables provider / app_shell 选桌网格 / 三子页主页按钮 / mock 桌台注册表 t-01~t-08）、F-W001 | xiaohei987（用户需求）+ ZCode（实现） |
| 2026-11-02 | 交互补全（用户指示）：① 订单状态页「再点一些」由仅终态展示改为**任意状态可见**（对齐 F-W010 入口时机口径），点击回点餐页开新单；② 订单 Tab 底部新增**合计栏**（共 N 单 · 各单金额总和） | 用户反馈：点「再点一些」应直接跳点餐页选下一单；订单页需汇总金额 | web/lib（order_status_page / app_shell OrdersTab） | xiaohei987（用户需求）+ ZCode（实现） |
| 2026-11-02 | 点餐页菜品卡片新增**数量步进器**（用户指示）：未加购显示「+」（多规格弹面板）；加购后显示「− 数量 +」——「+」按上次所选规格直接累加（规格记忆，无记忆时再弹面板），「−」递减、减到 0 回「+」；售罄菜品步进器可减不可加（F-W006）。新增 2 个 widget 测试（合计 27 个） | 用户反馈：每个烧烤都要能直接加减数量，不必每次进面板 | web/lib（dish_card 重构为 ConsumerWidget 带步进器 / menu_page、dish_detail_page 记录规格记忆 lastSkuByDishProvider）、F-W003 卡片交互增强 | xiaohei987（用户需求）+ ZCode（实现） |
| 2026-11-02 | **接口契约变更 + 功能新增（用户指示）**：订单页合计栏新增**结账按钮**，点击经呼叫服务接口（`type: "checkout"`）呼叫商家前来收款；成功后本会话内标记「已通知结账」并禁用，失败可重试。[service-call.md](../api/service-call.md) **激活原 `type` 预留项**：请求新增 `type` 字段（缺省=普通呼叫 / `checkout`=结账呼叫），响应回显 `type`，结账与普通呼叫分别冷却；mock 同步实现。新增 checkout_controller 2 个测试（合计 29 个） | 用户反馈：订单页要能一键呼叫商家结账 | [web/docs/spec/api/service-call.md](../api/service-call.md)（type 契约）、web/lib（checkout controller / app_shell 合计栏按钮 / mock type+独立冷却）、F-W013 呼叫类型扩展 | xiaohei987（用户需求）+ ZCode（实现） |
| 2026-11-02 | **用餐方式前置选择（用户指示，交互变更）**：扫桌台码/选桌进入时先弹「堂食 / 打包自取」选择页（选择持久化 `mode_{tableCode}`，重进不再弹，餐桌号页可随时切换）；选择**打包自取**后：① 点单页标题仅显示门店名（不显示桌号）；② 餐桌号页桌台卡显示「打包自取」，选桌网格当前桌不高亮（显示「空闲」，打包不占用桌台——mock 占用计算本就排除打包单）；③ 订单列表桌号位置显示「打包 · 取餐号 P-xx」；④ 下单确认页默认打包自取（切换双向同步会话模式）。影响：F-W015 用餐方式由确认页选择改为**进入时选定+确认页可改**；F-W001 进入流程加选择步骤 | 用户需求：扫码后先选堂食/打包，打包不绑定桌台展示 | web/lib（dining_mode provider / app_shell 选择页+模式化展示 / menu_page 标题 / order_confirm_page 默认值与同步）、F-W001、F-W015 | xiaohei987（用户需求）+ ZCode（实现） |
| 2026-11-03 | 变更登记入口统一：合并 debug 分支（变更文档已迁移为 `changes/` 目录）与 web 分支（`changes.md` 持续登记），目录结构采用 debug 版（含「变更详情文档」规则），记录补齐 web 侧全部条目并修正本目录下的相对链接；根 README.md 同步采用 `changes/` 目录口径并融合 web 侧最新进展与 ADR 状态，并修正顾客端「暂无代码」的过时描述（引言与目录树）；[service-call.md](../api/service-call.md) / [table.md](../api/table.md) 中「见 changes.md」引用同步改为本目录 | 恢复单一登记入口，消除 `changes.md` 与 `changes/` 并存的二义性 | README.md、web/docs/spec/changes/README.md（本文件，删除 web/docs/spec/changes.md）、web/docs/spec/api/（service-call.md、table.md 引用修正） | ZCode（AI 代拟，合并冲突处理） |
| 2026-11-04 | 合并 app 分支（app → debug）：backend MVP 及其文档并入仓库（现位于 app/backend/）；app 分支在旧 `changes.md` 上的 2 条登记（后端接口文档落地 / H5 参考实现）并入本表并按日期归位，删除 `web/docs/spec/changes.md`；[api/README.md](../api/README.md) 顶部补后端正式接口文档指引（`app/backend/docs/spec/api/`），错误码表补权威口径提示 | 恢复单一登记入口，保持 debug 侧目录结构与文档现状 | README.md、web/docs/spec/changes/README.md（本文件，删除 web/docs/spec/changes.md）、web/docs/spec/api/README.md | ZCode（AI 代拟，合并冲突处理） |

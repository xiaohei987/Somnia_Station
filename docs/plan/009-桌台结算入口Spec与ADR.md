# 桌台页「结算」入口：先写 Spec 与 ADR（本轮仅文档，不改代码）

## Context

用户需求：在商家端 App 桌台页给每张桌台加「结算」按钮，点击后弹出收款码页面（可切换微信/支付宝），并自动打开监听、监听是否收款成功。

探索确认的现状：
- 后端已有完整的桌台结算体系（[F-M010](docs/spec/features/app/f-m010-table-checkout.md)、backend-0002、app-0004）：`table_checkouts` 状态机（creating/waiting/review/paid/closed）、Vmq 建单、监听设备上报、签名回调+金额五重校验自动确认、同渠道同金额互斥、人工确认留痕。
- 商家端唯一结算入口在**呼叫页**（`openCallCheckout`，app.js:1907-2023，从 bill 呼叫进入）；桌台卡片只有 二维码/释放/编辑/删除 四个按钮（app.js:1500-1503）。
- 后端缺口：结算确认 `checkout._confirm`（checkout.py:295-313）不写 events 表 → 到账无实时提醒。
- 发起接口 `GET/POST /merchant/service-calls/{call_id}/checkout` 绑定结账呼叫；桌台直发需要按桌台的新入口。`table_checkouts.call_id` 为 NOT NULL（db.py:208），空置需空串哨兵或迁移。
- 收款码图片本身不落库（vmq_settings 只存摘要）；静态码展示需后端留存图片。

用户已确认两个取舍：① 展示**静态收款码图片**（收款设置上传的那张，可切微信/支付宝）；② 到账感知采用**结算页 5s 轮询 + 后端补写 `checkout.paid` 事件**。

关键设计（静态码 + 自动确认的兼容点）：静态码不改变确认口径——结算仍建 Vmq 订单（金额快照、同额互斥、签名回调全部保留），页面展示上传的收款码图片并醒目提示顾客**手输准确金额**（与 F-M010 manual_amount 口径一致），监听设备捕获到账 → Vmq 按金额匹配该结算单 → 签名回调自动确认。

## 新增文件

### 1. `docs/spec/features/app/f-m014-table-settlement-entry.md` — F-M014：桌台页结算入口与自动到账监听
> 上游：用户需求、backend-0002、app-0004、app-0006｜状态：规格定稿，待实施（ADR 评审通过后开发）｜范围：堂食桌台的商家侧直接结算入口

章节与要点：
- **入口与可见性**：就餐中（status==='dining'）且有活跃会话的桌台卡片，操作区首位新增主按钮「结算」；无活跃会话/无可结算订单时点击提示原因。店长与测试员工作台共用渲染（变更 004 约定），一并生效。
- **结算页交互**（复用现有 openSheet/replaceSheet 弹层与 openCallCheckout 的 UI 结构）：
  1. 打开先取该桌当前会话的待结算订单（明细+应收合计，口径同现有：`payment_origin='vmq'`、未收款、未取消、非 pending_pay）；
  2. 渠道选择（仅显示已核验渠道 1=微信/2=支付宝），发起后展示**该渠道收款设置上传的收款码图片** + 应收金额 + 「请提醒顾客扫码后准确输入 ¥X」警示；
  3. waiting 态 5 秒轮询；提供「切换渠道」（先 close 当前结算单→以另一渠道重新发起，遵守 uq_checkout_live_session 约束）与现有的人工确认/核对 Vmq/关闭/审计操作；
  4. 结算成功显示成功态；**付款完成不自动释放桌台**、不改变订单流转状态（F-M010 口径）；结算创建后的新订单不进快照。
- **自动监听**：① 打开结算抽屉时自动检查收款通知监听状态，离线则经 `somnia://listener-start` 深链自动拉起（与变更 005 同机制），失败仅提示不阻塞；② 结算页 5s 轮询；③ 后端在确认到账时写 `checkout.paid` 事件（payload：checkoutId、tableId、totalCents、source），商家端经现有 `GET /merchant/orders/events` 游标消费：响铃+振动、结算页若打开立即刷新为成功、订单/桌台收款状态刷新。
- **接口契约**（实施时登记 backend-checkout.md 与 changes/backend.md）：
  - `GET /merchant/tables/{table_id}/checkout` — 返回活跃结算单，或 `{checkout:null, channels, orders, totalCents}`；会话按「该桌最近未撤销桌台会话」解析（对比 call 版语义）。
  - `POST /merchant/tables/{table_id}/checkout` body `{channel}` — 复用 checkout.reserve/record_creation；结算单 call_id 空置（实施取空串哨兵或迁移可空，倾向空串免迁移），`_confirm` 的呼叫联动自然跳过。
  - 收款码图片留存：PUT `/merchant/payment-codes` 保存时同步留存图片（vmq_settings 增 wechat_image/alipay_image 列或等价存储，≤2MB base64）；结算页经新增/扩展接口取图，回退渲染 payUrl。
- **安全与限制**：到账确认仍仅由签名回调或人工确认触发，静态码展示不降低校验门槛；同账号同渠道同金额不并行自动收款（试点残余风险用户已接受）；测试门店禁止真实收款（服务端强制）；金额整数分。
- **验收标准**（checkbox，全部 `[ ]` 待实施）：入口可见性、无可结算订单提示、渠道切换（关单重建）、静态码图片展示与金额警示、监听离线自动拉起、5s 轮询、checkout.paid 到账提醒与页面刷新、测试门店收款限制、店长/测试员页面一致。

### 2. `docs/adr/app-0006-table-settlement-entry.md` — ADR-0006（app）：桌台页直接发起结算：静态收款码展示与自动到账监听
按模板（状态行 Proposed/日期 2026-11-08/范围：商家 H5、后端结算契约），含：
- **背景**：结算入口仅存在于呼叫页，依赖顾客主动发起结账呼叫；商家需要从桌台页直接对当前会话收款。用户明确选择展示静态收款码图片。
- **候选与对比**（每项含候选/对比/结论）：
  - D1 入口位置：桌台卡片内嵌按钮（选定）vs 顶栏全局收银钮 vs 仅保留呼叫页入口。
  - D2 收款码形式：静态码图片+保留 Vmq 建单与签名回调确认（选定，用户选择）vs payUrl 渲染码 vs 纯静态+人工确认（否决：无自动确认，与 app-0004「线索≠确认」一致）。
  - D3 发起契约：新增按桌台接口复用 checkout 域逻辑（选定）vs 复用呼叫接口自动创建 bill 呼叫（否决：污染呼叫列表、顾客端可见幻影呼叫）vs 仅在有结账呼叫时可用（否决：入口不可靠）。
  - D4 到账感知：轮询 + `checkout.paid` 事件写入现有 events 通道（选定）vs 仅轮询 vs 新建 SSE/WebSocket 通道（否决：现有机制够用）。
  - D5 监听自动化：打开结算页自动检查并深链拉起监听设备（选定，复用变更 005 机制）。
- **决策**：Proposed（待用户评审），引用并声明不推翻 backend-0002/app-0004 的确认口径。
- **后果**：收益（商家少一步、到账即时提醒）；代价（收款码图片落库、call_id 空置处理、新契约）；跟进事项（实施时同步 backend-checkout.md、data-model.md、changes/backend.md、离线缓存升版）。

## 修改文件

1. `docs/spec/features/app/README.md` — 功能索引表新增 F-M014 行（上游、里程碑「待实施」、文档链接）。
2. `docs/adr/README.md` — 商家端表新增 app-0006 行（Proposed，2026-11-08）。
3. `docs/spec/features/app/f-m010-table-checkout.md` — 顶部现状注记补一句交叉引用：桌台页直发结算入口见 F-M014（确认口径以本文档为准）。
4. `docs/spec/changes/app/README.md` — 变更记录表首行登记（2026-11-08）：变更内容=新增 F-M014 规格与 ADR app-0006（规格定稿待评审，未改代码），链接两文档并概述要点；原因=用户需求：桌台页直接收款+自动监听到账；影响范围=F-M014/F-M010/features 索引/adr 索引，实施时将波及 backend-checkout.md、data-model.md、changes/backend.md、商家 H5 与测试员工作台；提出人=xiaohei987（需求）+ ZCode（撰写）。

## 明确不做（本轮）

- 不改任何代码（`app.js`、`merchant_checkout.py`、`checkout.py`、`db.py` 均不动）；不实施接口；不动 PRD（沿 F-M010 先例以「用户需求」为上游，PRD 收款章节缺口在交付说明中提示）。
- 独立 013 变更详情文档留到实施轮再建（沿变更 010 先例：规格期仅主表登记）。

## 验证

- 文档-only：逐项自查编号连续性（F-M014、app-0006、变更表日期排序）、相对链接可达（从 docs/spec/features/app/、docs/adr/ 出发）、与 F-M010/app-0004/backend-0002 口径无冲突（确认来源、不自动释放桌台、同额互斥、测试门店限制）。
- 交付时说明：PRD 无对应 US 的缺口、实施轮的文档联动清单。
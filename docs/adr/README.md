# 架构决策记录（ADR）

> ADR（Architecture Decision Record）记录重要的技术决策及其背景，回答「**为什么这样做**」。决策被记录后，只能通过新的 ADR 推翻（旧的标记为 Superseded），不允许悄悄改。
>
> 本目录统一收纳三端 ADR。文件命名 `<端>-<编号>-<短横线标题>.md`（`web-` 顾客端 / `app-` 商家端 / `backend-` 后端），**编号按端独立递增**：同一编号在不同端指向不同决策。

## 使用规则

1. 文件命名：`<端>-NNNN-短横线标题.md`，四位递增编号，编号不复用、文件不删除；
2. 状态流转：`Proposed 提议中` → `Accepted 已接受` → `Superseded 已被取代` / `Deprecated 已废弃`；
3. 团队讨论通过后，由记录人把状态改为 Accepted，并注明日期与参与人；
4. 每个决策项（D1、D2…）都应有候选对比与明确结论，不允许留空白进入开发。

## ADR 列表

### 顾客端（web）

| 编号 | 标题 | 状态 | 日期 |
| --- | --- | --- | --- |
| [0001](web-0001-tech-stack-tbd.md) | 顾客端技术栈选型 | Accepted（已接受；D5 渲染器待原型实测后定） | 2026-11-01 |
| [0002](web-0002-order-status-refresh.md) | 顾客端订单状态刷新机制 | Accepted（已接受） | 2026-11-01 |
| [0003](web-0003-table-session-auth.md) | 顾客端桌台会话与鉴权处理 | Accepted（已接受） | 2026-11-01 |
| [0004](web-0004-scan-entry-flutter-web.md) | 扫码入口由 Flutter Web 构建承载并完成两端联调 | Accepted（已接受；代码实施完成，联调 A–E 已核销 2026-11-06） | 2026-11-06 |
| [0005](web-0005-store-data-consistency.md) | 桌台会话限定跨端数据并自动同步 | Accepted（已接受；实施完成，2026-11-07 自动化验收通过） | 2026-11-07 |

### 商家端（app）

| 编号 | 标题 | 状态 | 日期 |
| --- | --- | --- | --- |
| [0001](app-0001-tech-stack-tbd.md) | 商家端技术栈选型 | Superseded（已被 [0002](app-0002-merchant-ui-redesign.md) 取代，原规划未实施） | 2026-11-01 |
| [0002](app-0002-merchant-ui-redesign.md) | 现有商家 App 前端渐进式改版 | Accepted（已实施） | 2026-11-04 |
| [0003](app-0003-unified-merchant-tester.md) | 统一商家账号与隔离测试工作台 | Accepted（已实施，2026-11-07 完成角色边界移除） | 2026-11-05 |
| [0004](app-0004-embedded-payment-listener.md) | 商家 App 监听收款通知，由后端对接 Vmq | Proposed（已接入，真实到账待验收） | 2026-11-05 |
| [0005](app-0005-qr-menu-customer-web.md) | 桌台码与菜单页接入顾客端 Web 页面，菜单数据以顾客端为准 | Accepted（已接受，2026-11-06） | 2026-11-06 |
| [0006](app-0006-table-settlement-entry.md) | 桌台页直接发起结算：静态收款码展示与自动到账监听 | 已实施（2026-11-10） | 2026-11-08 |
| [0007](app-0007-self-signed-cert-pinning.md) | 无域名部署的收款监听 HTTPS 信任锚：自签证书 + 构建期指纹锁定 | Accepted（已实施，2026-11-16 真机验证通过） | 2026-11-16 |
| [0008](app-0008-in-app-update.md) | 商家 App 应用内更新：Gitee 公开 Release + 官方更新服务 | Accepted（已实施并完成真实 Release、真机覆盖升级、强制更新弹窗，以及模拟器 SHA-256 篡改/签名不一致/下载失败/检查失败补验；签名密钥轮换，旧版需卸载重装；取消安装/beta 设备侧经用户确认不再补测；不做多机型适配测试） | 2026-12-11 |

### 后端（backend）

| 编号 | 标题 | 状态 | 日期 |
| --- | --- | --- | --- |
| [0001](backend-0001-backend-tech-stack.md) | 后端技术栈与部署形态（含 Q1/Q3/Q4/Q5/Q7 落地口径） | Accepted（MVP 已落地，待团队评审） | 2026-11-01 |
| [0002](backend-0002-vmq-table-checkout.md) | Vmq 桌台结算试点 | Proposed（试点已实现，真机验收暂缓） | 2026-11-05 |
| [0003](backend-0003-table-scoped-checkout.md) | 桌台结算作用域由会话改为桌台，启用时补标存量订单 | Accepted（已接受并实施） | 2026-11-10 |

## ADR 模板

````markdown
# ADR-NNNN（<端>）：<标题>

| 状态 | Proposed / Accepted / Superseded | 日期 | YYYY-MM-DD | 范围 | 影响的模块 |
| --- | --- | --- | --- | --- | --- |

## 背景
为什么现在需要做这个决策。

## 候选与对比
每个决策项列出候选、优缺点、倾向与理由。

## 决策
结论（讨论日期、参与人）。

## 后果
采纳后带来的影响：收益、代价、需要跟进的事项。
````

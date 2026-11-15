# ADR-0003：顾客端桌台会话与鉴权处理

| 状态 | Accepted（已接受，2026-11-01） | 日期 | 2026-11-01 | 范围 | `web/`（顾客端） |
| --- | --- | --- | --- | --- | --- |

## 背景

顾客端为**匿名点餐**：无注册登录，顾客身份由「扫码进入的桌台」确定（总体 PRD §7 安全要求：顾客端按桌台会话 token 隔离）。接口草案 §2 已约定会话方案：扫码后 `POST /sessions` 以 tableCode 换取 `tableToken`，后续以 `Authorization: Bearer` 携带。本 ADR 记录**客户端侧**的落地决策——URL 深链解析、凭据存取、失效处理、购物车隔离——作为 [F-W001](../spec/features/web/f-w001-scan-enter.md) / [F-W006](../spec/features/web/f-w006-cart.md) / [F-W008](../spec/features/web/f-w008-order-submit.md) / [F-W012](../spec/features/web/f-w012-network-error.md) 的统一依据。依赖 [ADR-0001](web-0001-tech-stack-tbd.md) 的 D2（go_router）与 D4（shared_preferences）结论。

## 候选与对比

### D1 桌台码 URL 解析（深链）

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **go_router 深链路由** | Flutter 官方维护，声明式；浏览器 URL 直达解析 `/t/{tableCode}` 开箱即用；与路由体系统一 | 无明显短板 |
| 自行解析 window.location | 完全可控 | 重复造轮子，与路由体系割裂，刷新 / 分享等场景难覆盖 |

**倾向：go_router 深链。** URL 约定：`https://…/t/{tableCode}`（接口草案 §3.2，与商家端生成的桌台二维码内容一致，商家端 FR-M12）。

### D2 会话凭据（tableToken）存取

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **shared_preferences 持久化** | 刷新 / 关页面后重进可恢复会话，配合「30 分钟保留购物车」需求（US-W001） | 本地明文存储；tableToken 为短时效、低敏、桌台绑定的凭据，风险可接受 |
| 仅内存保存 | 不落盘 | 页面刷新即丢，30 分钟保留购物车无法满足 |

**倾向：shared_preferences 持久化**，存储键包含 tableCode 以隔离不同桌台：`session_{tableCode}`。

### D3 会话失效（401x）处理

- 拦截器捕获 `401x` → 以当前 tableCode 重新 `POST /sessions` 建会话 → **重放原请求一次** → 仍失败则提示用户（F-W012）；
- 重放仅一次，防止循环重试；重建会话**不丢失**未提交购物车（购物车与 tableToken 分键存储，见 D4）。

**倾向：自动重建 + 单次重放。**

### D4 购物车与桌台的隔离

- 购物车按 `cart_{tableCode}` 键存储，30 分钟过期（F-W001 / F-W006 约定）；
- 不同桌台（不同 tableCode）购物车互不可见，杜绝串桌串车。

**倾向：按 tableCode 分键 + 过期时间戳。**

## 决策（已接受）

> 2026-11-01 由仓库维护人确认接受（参与人：xiaohei987）。

- D1 结论：**go_router 深链解析 `/t/{tableCode}`**（已接受；依赖 ADR-0001 D2 结论）
- D2 结论：**shared_preferences 按 `session_{tableCode}` 持久化 tableToken**（已接受）
- D3 结论：**401x 自动重建会话 + 单次重放**（已接受）
- D4 结论：**购物车按 `cart_{tableCode}` 隔离，30 分钟过期**（已接受）

## 后果

- 收益：匿名点餐下仍可按桌台隔离鉴权与数据；刷新 / 重进不丢会话不丢车；会话失效对用户透明（无感恢复）；
- 代价：依赖后端「同 tableCode 30 分钟内会话延续」语义（接口评审需确认，见 session.md 待评审项）；token 本地明文存储的敏感面，由后端短时效 + 桌台绑定设计收敛；
- 跟进事项：tableToken 有效期、续期与吊销机制在后端选型（总体 PRD Q5）后补充进本文与接口文档；微信内置浏览器返回键与深链行为需专项验证（PRD §6 设计考虑）。

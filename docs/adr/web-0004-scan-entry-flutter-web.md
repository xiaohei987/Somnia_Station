# ADR-0004：扫码入口由 Flutter Web 构建承载并完成两端联调（顾客端）

| 状态 | Accepted（已接受，2026-11-06） | 日期 | 2026-11-06 | 范围 | `web/`（顾客端）· `app/backend`（托管与演示数据）· 商家端契约（F-M005） |
| --- | --- | --- | --- | --- | --- |

## 背景

桌台二维码由商家端生成（[F-M005](../spec/features/app/f-m005-tables.md)，后端 `/merchant/tables/{id}/qrcode*`），内容固定为 `{base}/t/{tableCode}`。当前扫码打开的是后端托管的原型 H5（`app/backend/static/customer/`，纯 HTML/JS），而顾客端的正式交付物是 `web/` 的 Flutter Web 工程：功能完整（F-W001~F-W015）、深链就绪（[ADR-0003](web-0003-table-session-auth.md) D1），但其构建产物无人托管，扫码后进不了 Flutter 页。后端 [ADR-0001](backend-0001-backend-tech-stack.md) 已预留「Flutter Web 上线时 H5 可整体下线」方向。

本次由维护人确认三件事：① 扫码入口 = `web/` 构建的 Flutter 顾客端页面，旧 H5 顾客页**彻底下线**；② 菜品详情页（[F-W005](../spec/features/web/f-w005-dish-detail.md)）复用 `GET /api/v1/menu` + `dishById`，一并纳入真实后端联调；③ 两端演示数据（菜单、图片、规格等）**以顾客端 mock 为准**，后端种子数据对齐，消除「同一扫码入口、两套菜单长相」的联调噪音。

## 候选与对比

### D1 扫码入口页面

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **Flutter Web 构建** | 交付物唯一：spec、mock、测试均以 Flutter 端为准；规格 / 购物车 / 订单轮询等能力齐备 | 部署依赖 Flutter SDK 构建产物 |
| 保留 H5 原型 | 无构建依赖 | 双顾客端并存，交互与数据漂移，spec 与测试重复维护 |
| 双入口并存（H5 兜底） | 构建缺失时仍可用 | SW / 缓存作用域相互干扰，验收口径分裂 |

**倾向：Flutter Web 构建，旧 H5 删除。**

### D2 构建产物托管方式

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **后端同源托管**（`app/backend/static/flutter/`，由同步脚本拷入构建产物） | 二维码 base 不变；同源免 CORS；局域网手机直达；部署仍是单服务 | 后端目录出现前端产物（不入库，`.gitignore`） |
| 独立静态服务器 / CDN | 职责分离 | 二维码与 API 跨源需 CORS；本地部署多进程 |
| `flutter run -d web-server` 常驻 | 免构建 | 非发布形态，性能与稳定性差 |

**倾向：后端同源托管。**

### D3 深链与静态资产路径

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **保留 `/t/{tableCode}` + `<base href="/">`**：后端根级提供 `main.dart.js` / `flutter_bootstrap.js` / `assets/` / `canvaskit/` / `images/` 等前缀，`/t/{code}/…` 子路径统一回落应用入口（SPA fallback） | 二维码 URL 契约不变（F-M005、既有测试与已打印码依赖）；go_router 子路由（详情 / 确认 / 订单状态）刷新可恢复 | 后端需按前缀补静态路由 |
| 改 `/app/` 前缀 + base-href 改造 | 命名空间隔离干净 | 二维码内容与已打印码全部作废，文档与测试连锁改动 |

**倾向：保留 `/t/{tableCode}` + 根级资产路由 + SPA fallback。**

### D4 顾客端 API 地址策略

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **同源默认 + 显式 mock 开关**：`API_BASE_URL` 为空且 Web 平台时默认同源 origin；`API_MOCK=true` 才启用内置 mock | 托管构建零配置；换部署地址无需重新构建；mock 演示模式显式化 | `flutter run` 不带参数不再默认 mock，开发命令需同步（`start_web.bat` / README） |
| 仅构建期注入 `API_BASE_URL` | 行为显式 | 每个部署地址都要单独构建；空值静默进 mock 易踩坑 |

**倾向：同源默认 + `API_MOCK` 显式开关。**

### D5 旧 H5 顾客页处置

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **彻底删除** `static/customer/` | 单一入口；`sw.js` / `pwa.js` 中顾客页缓存逻辑一并清理 | 后端浏览器测试（`ui_test.py` 顾客段）需重写为 Flutter 页驱动；部署必须先构建 |
| 保留为构建缺失兜底 | 容灾 | 与 D1「唯一入口」矛盾 |

**倾向：彻底删除（维护人确认）。**

### D6 顾客端离线能力（Service Worker）

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **不同步 `flutter_service_worker.js`**，顾客端暂不做离线缓存 | 避免与商家 H5 根作用域 `/sw.js` 冲突（互抢缓存、陈旧 index） | 顾客端刷新依赖在线 |
| 启用 Flutter SW | 离线可打开 | 作用域 `/` 与商家 SW 冲突，需专项设计 |

**倾向：暂不启用；后续如需离线，以 `/t/` 作用域专项设计再立项。**

### D7 可测试性与无障碍

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **启用 Flutter semantics**（`ensureSemantics`） | CanvasKit 页面产生可被 Playwright 查询的 DOM，`ui_test.py` 可 DOM 断言；屏幕阅读器可用 | 少量运行时开销 |
| canvas-only | 渲染最轻 | 自动化只能截图比对，无法 DOM 断言 |

**倾向：启用 semantics。**

### D8 演示数据集口径

| 候选 | 优点 | 风险 / 成本 |
| --- | --- | --- |
| **以顾客端 mock 为唯一权威**（52 道烧烤：分类 / 菜品 / 价格 / 描述 / 月销 / 图片 / 辣度规格 / 售罄样例），后端 seed 对齐 | 两端演示一致；spec 示例、mock、演示库同源 | seed 重写、旧测试与文档示例更新、本地库重建 |
| 后端保留旧 18 道中餐数据 | 不动 seed | 扫码进 Flutter 页看到的真实数据与 mock / spec 演示不一致 |

**倾向：以 web 端数据为准（维护人确认）。** 桌台不迁移：mock 的 `t-01..t-08`、`t-closed` 等是 mock 专属演示行为，后端保持现有 6 桌编码（`t-a1b2c3` 等，已与 mock「3号桌」对应），已打印二维码与既有测试不受影响。

## 决策（已接受）

> 2026-11-06 由仓库维护人确认接受（参与人：xiaohei987）。

- D1 结论：**Flutter Web 构建为唯一扫码入口，旧 H5 删除**（已接受）
- D2 结论：**后端同源托管构建产物**（已接受）
- D3 结论：**保留 `/t/{tableCode}`、根级资产路由、`/t/{code}/…` SPA fallback**（已接受）
- D4 结论：**API 地址同源默认 + `API_MOCK` 显式开关**（已接受）
- D5 结论：**旧 H5 顾客页彻底下线**（已接受）
- D6 结论：**顾客端暂不启用 Service Worker**（已接受）
- D7 结论：**启用 semantics**（已接受）
- D8 结论：**演示数据以顾客端 mock 为准，后端 seed 对齐；桌台不迁移**（已接受）

## 两端联调契约（顾客端 web ↔ 商家端 app ↔ 后端）

- **二维码**：商家端 F-M005 工作台查看 / 下载 / 重生成，后端 `/merchant/tables/{id}/qrcode*` 输出，内容固定 `{base}/t/{tableCode}`；base 必须顾客设备可达。
- **进入与身份**：顾客扫码 → Flutter 页 go_router 解析 `/t/{tableCode}`（[ADR-0003](web-0003-table-session-auth.md)）→ `POST /api/v1/sessions` 换 tableToken，`401x` 自动重建会话。
- **菜单与详情**：商家端 F-M004 维护菜单 → `GET /api/v1/menu`（金额整数分、camelCase、specs/skus）→ 顾客菜单页与菜品详情页（F-W005）共用同源菜单数据，`dishById` 客户端定位，不新增详情接口。
- **下单与接单**：顾客 `POST /api/v1/orders` → 商家工作台订单页（F-M003）接单 / 拒单 → 顾客 `GET /api/v1/orders/{id}` 轮询（[ADR-0002](web-0002-order-status-refresh.md)，5s）反映状态。
- **呼叫与结账**：顾客 F-W013 呼叫 / 一键结账 → 商家端呼叫页（F-M008）处理。
- **数据口径**：演示数据以 `web/lib/core/mock/mock_adapter.dart` 为权威（D8）；图片全部为工程内本地图 `/images/menu/…`，随 Flutter 构建产物提供并由后端同源路由（原 https 直链因图床防盗链与 CanvasKit CORS 加载失败，2026-11-07 内化，见 changes/backend.md）。
- **执行清单**：联调的环境准备、契约核对与逐项用例见 [两端联调清单](../spec/integration/README.md)（实施后核销并登记执行记录）。

## 后果

- 收益：扫码直达正式顾客端；两端演示与文档示例统一为烧烤数据集；自动化测试有 DOM 可断言；部署仍是单服务。
- 代价：部署强依赖 Flutter 构建（缺失时 `/t/*` 返回引导页）；本地库需重建以加载新 seed；`ui_test.py` 顾客段重写；`flutter run` 无参默认行为变化。
- 跟进事项：① 代码实施（后端托管路由与同步脚本、`app_config` 同源默认、seed 重写、测试改造、文档示例同步）另行落地；② 顾客端离线（SW `/t/` 作用域）待需求；③ 实施完成后 F-W001 / F-W005 / F-W009 的联调验收项逐条核销，状态改「已实现」。

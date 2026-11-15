# F-W001：扫码进入点餐页

| 上游需求 | US-W001 / FR-W01 | 优先级 | P0（M1） | 状态 | 已实现（2026-11-06 联调核销） |
| --- | --- | --- | --- | --- | --- |

## 1. 功能描述

顾客在门店内用手机扫描桌台二维码，进入**顾客端 Flutter Web 应用**（`web/` 工程构建产物，由后端同源托管，见 [ADR-0004](../../../adr/web-0004-scan-entry-flutter-web.md)）后自动识别 URL 中的桌台编码（tableCode），建立桌台会话并进入「本桌」点餐页，展示门店名与桌台号（如「XX 烧烤 · 3号桌」）。顾客全程无需手动选择门店、桌台，也无需注册登录。

## 2. 交互流程

1. 顾客用微信内置浏览器 / 手机浏览器扫描桌台二维码，打开形如 `https://…/t/{tableCode}` 的 URL；
2. 后端在 `/t/*` 同源返回 Flutter 构建入口（ADR-0004 D2/D3），页面路由层解析路径中的 `tableCode`（深链直达，见 [ADR-0003](../../../adr/web-0003-table-session-auth.md)）；
3. 调用「建立桌台会话」接口，以 `tableCode` 换取 `tableToken`，并取得桌台信息（桌台号）与门店信息（门店名、公告、是否营业中）；
4. 页面展示「门店名 · 桌台号」与门店公告，随后进入菜单页（F-W002）；
5. 若本地存在同一桌台 30 分钟内的有效会话与未提交购物车，直接恢复现场（购物车内容保留，见 F-W006）。

```mermaid
graph TD
    A[扫码打开 /t/{tableCode}] --> B{解析 tableCode}
    B -- 本地有有效会话 --> C[恢复会话与购物车]
    B -- 无 --> D[POST /sessions 建立会话]
    D -- 成功 --> E[展示 门店名·桌台号]
    D -- 404x / 1003 --> F[错误页 + 重新扫码按钮]
    C --> E
    E --> G[进入菜单页]
```

## 3. 规则与边界

- **tableCode 解析**：仅识别 `/t/{tableCode}` 路径形态；缺失或格式非法时按「无效桌台码」处理；
- **无效 / 停用桌台**：接口返回 `404x`（桌台码无效）或 `1003`（桌台已停用）时，展示友好错误页（说明原因），提供「重新扫码」按钮，不出现白屏或裸报错；
- **门店未营业**：门店信息 `open = false` 时仍允许进入并浏览菜单，但在提交订单环节拦截（见 F-W008），页面顶部展示「门店未营业」提示；下次刷新门店信息时更新状态；
- **会话有效期**：`tableToken` 的有效期与刷新机制以后端正式接口文档为准（接口草案 §2 待补充）；客户端收到 `401x` 时自动重建会话并重试原请求（见 F-W012、ADR-0003）；
- **重复进入**：同一桌台 30 分钟内重复进入，保留未提交的购物车内容；超过 30 分钟视为新会话，购物车清空（清空前无需提示）；
- **网络失败**：建立会话失败时按统一异常机制提示并提供重试入口（F-W012），不进入菜单页；
- **托管与构建**（ADR-0004 D2/D3/D5）：`/t/*` 由后端返回 Flutter 构建入口，`/t/{tableCode}` 之外的子路径（如 `/t/{code}/dish/{id}`）同样回落应用入口由前端路由恢复；后端缺少构建产物时返回引导页（提示先 `flutter build web` 并执行同步脚本），不出现白屏；旧 H5 原型（`static/customer/`）已下线，不得残留任何入口；
- **门店名来源**：门店名必须来自接口返回，禁止前端写死。

## 4. 验收标准

- [x] 扫描桌台码打开 URL（形如 `https://…/t/{tableCode}`）后，页面解析 tableCode 并展示「门店名 · 桌台号」（如「XX 烧烤 · 3号桌」）
- [x] 扫描商家端生成的二维码（真实打印码 / 商家工作台展示码）进入的是顾客端 Flutter Web 页面（非 H5 原型），页面由后端同源托管
- [x] 深链子路径（如 `/t/{code}/dish/{id}`、`/t/{code}/confirm`）直接刷新或分享打开可恢复对应页面
- [x] tableCode 无效或已停用时，显示友好错误页，提供「重新扫码」按钮
- [x] 后端缺少 Flutter 构建产物时，`/t/*` 返回明确引导页而非白屏
- [x] 同一桌台 30 分钟内重复进入，保留未提交的购物车内容
- [x] 门店名正确显示且来自门店信息接口（非写死）
- [x] 门店未营业时可进入浏览，但页面有明显「门店未营业」提示
- [x] 建立会话的网络失败有统一提示与重试入口，不白屏
- [x] 扫码到菜单首屏可见 ≤ 3s（普通 4G，总体 PRD §7）

> **验收证据（2026-11-10 复验核销）**：全量回归（2026-11-10 复验）：后端 `pytest tests/test_*.py` 134 passed / 2 skipped / 3 subtests；`flutter analyze` 无问题、`flutter test` 98 项全绿（含本轮新增「分类联动与加载态」「会话错误页」测试）。逐条证据如下；「商家二维码真机扫码」等现场人工项沿用[两端联调清单](../../integration/README.md)口径。
> 1. 扫码 URL 解析桌号并展示「门店名 · 桌台号」——`ui_test.py` 步骤 1–2（「XX 烧烤 · 3号桌」）、`test_store_multitenant_browser.py`（三门店各自桌名）
> 2. 商家二维码进 Flutter Web 同源托管（非 H5）——`test_customer_web_entry.py`（`flutter_bootstrap.js` / `main.dart.js`、旧 H5 已 404）
> 3. 深链子路径刷新/分享恢复——`test_customer_web_entry.py::test_spa_fallback_for_deep_links`（`/t/{code}/dish/…`、`/confirm` 回落应用入口），联调 A3 探针
> 4. 无效/停用码友好错误页 + 重新扫码——`test_session_consistency_browser.py`（旧码显示「桌台码无效」）、`session_error_page_test.dart`（404x 展示原因 + 「重新扫码」回扫码引导）
> 5. 缺构建产物引导页——`test_customer_web_entry.py::test_no_build_guide_page`（503 + `flutter build web` / `sync_flutter_web` 指引，非白屏）
> 6. 同一桌台 30 分钟内保留购物车——`cart_controller_test.dart`（TTL 30 分钟 + 按桌隔离）、`test_session_consistency_browser.py`（刷新恢复购物车）
> 7. 门店名来自接口——`widget_menu_page_test.dart`（标题取自会话数据）、`test_store_multitenant_browser.py`（三门店名称各不相同）
> 8. 未营业可浏览且有提示——`test_store_workflow_browser.py`（关店后顾客页 10 秒内出现「门店未营业」，可浏览、提交拦截）
> 9. 会话失败统一提示 + 重试——`session_error_page_test.dart`（网络失败 → 统一文案 + 「重试」重新发起请求，不白屏）
> 10. 扫码到菜单首屏 ≤3s——本机无头 Chromium 探测（隔离后端 + 真实构建）：菜单首屏 2.36s（冷）/ 1.50s（热）≤3s；普通 4G 真机计时属现场人工项（与联调清单 A5 真机口径一致）

## 5. 依赖

- 涉及接口：[建立桌台会话](../../api/web-session.md)、[桌台与门店信息](../../api/web-table.md)（营业状态刷新可选）
- 相关决策：[ADR-0004 扫码入口由 Flutter Web 构建承载](../../../adr/web-0004-scan-entry-flutter-web.md)（托管与两端联调契约）、[ADR-0003 桌台会话与鉴权](../../../adr/web-0003-table-session-auth.md)（URL 深链解析、tableToken 存取）、[ADR-0002 订单状态刷新](../../../adr/web-0002-order-status-refresh.md)（无直接依赖，编号连续）
- 相关功能：F-W002 菜单展示（下游）、F-W006 购物车保留、F-W012 统一异常处理
- 其他端配合：桌台二维码内容由商家端生成（商家端 FR-M12，URL 约定见接口草案 §3.2）

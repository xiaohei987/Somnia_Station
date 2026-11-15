# 两端联调清单（首轮：扫码入口切换 Flutter Web 构建）

> 2026-11-07：桌号不一致反馈后的新一轮核查、实施要求与验收见[跨端数据一致性规格](store-data-consistency.md)（已实施并于 2026-11-07 完成自动化验收核销）。本页为历史执行记录；尤其 C8/C9 主要验证顾客接口而非已打开的 Flutter 页面自动更新，页面级证据以新规格记录为准。

| 状态 | 已执行（2026-11-06，自动化覆盖；真机扫码人工复核项见下） | 制定日期 | 2026-11-06 | 关联 | [ADR-0004](../../adr/web-0004-scan-entry-flutter-web.md) · [变更详情](../changes/web/2026-11-06-扫码入口切换FlutterWeb构建并完成两端联调.md) |
| --- | --- | --- | --- | --- | --- |

> 执行环境：`app/backend`（重建种子库后 `python run.py`，XX 烧烤数据集）；顾客端
> `flutter build web` + `sync_flutter_web.py` 同源托管；Playwright 无头 Chromium
> 驱动 Flutter semantics DOM（ADR-0004 D7）。执行证据：`tests/ui_test.py` 全流程
> 通过、`tests/smoke_test.py` 49/49、`python -m pytest tests` 107 passed、
> `tests/test_customer_web_entry.py` 8/8、浏览器探针截图 `docs/screenshots/01~24`。

## 1. 目标与范围

在真实环境验证维护人确认的三件事成立：

1. 商家端（app，F-M005）生成的桌台二维码，扫码进入的是 `web/` 构建的顾客端 Flutter Web 页面（后端同源托管，ADR-0004 D1–D5），旧 H5 无残留入口；
2. 菜单、图片、规格等演示数据以顾客端 mock 为准（D8），后端种子对齐后两端展示一致；
3. 顾客下单 ↔ 商家接单 / 拒单 ↔ 顾客订单状态轮询的全链路闭环，含菜品详情（F-W005）真实数据。

商家端二维码的生成、查看、下载、重生成流程本身不变（F-M005），本轮只验证其输出指向与顾客可达性。

## 2. 环境准备

| 项 | 要求 |
| --- | --- |
| 后端 | `app/backend`：`python run.py`（默认 :8000）；联调前删除 `data/somnia.db*` 重建种子库 |
| 顾客端构建 | `cd web && flutter analyze && flutter test` 全绿 → `flutter build web` → `python app/backend/scripts/sync_flutter_web.py`（拷贝至 `static/flutter/`，跳过 `flutter_service_worker.js`） |
| 商家端 | 浏览器打开 `/m/`（或 Android 容器）；账号 manager / manager123（统一商家账号，ADR-0003） |
| 手机 | 与服务机同 Wi-Fi，用真实打印码或商家工作台展示码扫码；本机浏览器访问时落地页 `/` 已自动给出局域网地址 |
| 地址可达性 | base 必须顾客设备可访问（`PUBLIC_BASE_URL` 或按请求 Host 推断）；换服务地址后需重新获取打印二维码（F-M005） |

## 3. 演示数据口径（以顾客端 mock 为准，D8）

- 门店：XX 烧烤；公告：今日推荐：香菜牛肉 / 掌中宝 / 烤韭菜；本店支持线下收款；
- 桌台：6 张，3号桌 = `t-a1b2c3`（不迁移 mock 的 t-01..t-08 / t-closed 等演示码）；
- 菜单：5 分类（牛羊猪肉串 / 鸡鸭串 / 海鲜鱼串 / 蔬菜菌菇 / 主食小吃）52 道 d3001–d3052，金额整数分；
- 售罄样例：仅 d3032 干鱿鱼；规格：全部菜品带辣度组（不辣 / 微辣 / 中辣，零差价，`skuId = <dishId>-bland|-mid|-hot`）；
- 图片：全部为工程内本地图 `/images/menu/…`（随构建产物同源提供；原 https 直链 nximg / zhimg / sinaimg 因防盗链与 CORS 于 2026-11-07 内化，见 changes/backend.md）。

## 4. 接口契约核对表

| 环节 | 接口 | 关键契约 | 依据 |
| --- | --- | --- | --- |
| 会话 | `POST /api/v1/sessions` | `{tableCode, deviceInfo, previousToken?}` → `tableToken` + table + store；`401x` 自动重建 + 单次重放 | [session.md](../api/web-session.md)、ADR-0003 |
| 桌台 | `GET /api/v1/tables/{table_code}`、`GET /api/v1/tables` | store `{name, announcement, open}`；选桌列表 `status = idle|dining` | [table.md](../api/web-table.md) |
| 菜单 | `GET /api/v1/menu` | `categories[].dishes[]`：price 整数分、`status on|soldout`、`specs`/`skus`、camelCase | [menu.md](../api/web-menu.md) |
| 下单 | `POST /api/v1/orders` | `items[].skuId`、`clientOrderNo` 幂等、`diningType`、`note`；错误 1001 售罄 / 1003 桌台停用 / 1005 规格失效 | [order.md](../api/web-order.md) |
| 订单状态 | `GET /api/v1/orders/{id}` | `pending_accept → cooking → completed / cancelled`（v1 无 `pending_pay`）；拒单必填原因 | [order.md](../api/web-order.md)、ADR-0002 |
| 呼叫 | `POST /api/v1/service-calls` | 普通呼叫 / 结账呼叫；冷却 1007 | [service-call.md](../api/web-service-call.md) |
| 商家侧 | 登录、订单列表 / 接单 / 拒单 / 完成、桌台与二维码 `/merchant/tables/{id}/qrcode*`、菜单维护 | 重生成旧码立即失效；菜单变更 ≤ 10s 生效到顾客端 | `docs/spec/api/`（merchant、orders、menu、merchant-auth） |
| 错误码 | 通用表 | `401x` / `404x` / 业务码 | 两端 api/README 错误码表 |

## 5. 联调用例

### A 入口与托管（ADR-0004 D1–D5）

- [x] **A1 无构建兜底**：未执行 build + sync 时，访问 `/t/t-a1b2c3` 返回引导页（提示构建与同步步骤），不白屏 — `test_customer_web_entry.py::test_no_build_guide_page`
- [x] **A2 构建后进入**：`/t/t-a1b2c3` 返回 Flutter 页面，展示「XX 烧烤 · 3号桌」与门店公告 — `ui_test.py` 步骤 1–2
- [x] **A3 深链恢复**：进入 `/t/t-a1b2c3/dish/d3001` 后直接刷新，页面恢复对应菜品详情 — 浏览器探针（截图目录）
- [x] **A4 资产同源**：`main.dart.js` / `flutter_bootstrap.js` / `assets/` / `canvaskit/` / `/images/menu/beef1.jpg` 均同源 200，控制台无报错 — `test_customer_web_entry.py` + `ui_test.py`（外部图床 CORS 失败按 F-W003 回退占位，不计报错）
- [x] **A5 二维码地址**：商家工作台 QR 弹窗的 URL 为 `{base}/t/{code}` — `smoke_test.py` [9]（url/PNG 断言）+ `ui_test.py` QR 弹窗；原落地页 `/` 已于 2026-11-07 废除；**真机扫码人工复核待维护人执行**

### B 顾客端真实后端全流程

- [x] **B1 菜单加载**：5 分类 52 道菜、分类联动正常（F-W002）；本地图与 https 图均渲染（失败回退占位，F-W003）；搜索命中/空态由 widget 测试 + `GET /menu?q=` 接口测试覆盖（F-W004）— `ui_test.py` + `widget_menu_page_test.dart`
- [x] **B2 售罄展示**：干鱿鱼 d3032 整卡置灰，规格面板不弹出（F-W003/F-W014）— `ui_test.py`（售罄标注断言）
- [x] **B3 菜品详情**：香菜牛肉 d3001 展示 ¥5、月销、描述；返回菜单停留在原分类（F-W005）— `ui_test.py`（价格/描述/月销；月销数字随下单累加不断言固定值）
- [x] **B4 规格加购**：必选辣度未选完按钮置灰；选完按 `skuId` 入车；组合单价 = 基准价（零差价）（F-W014）— `ui_test.py`
- [x] **B5 购物车**：常驻栏合计实时正确（¥10 = 2×500 分）；面板行展示；步进器加购正常；同菜品不同规格分行 / 移除 / 清空由 `cart_panel_test.dart` 等 widget 测试覆盖（F-W006）— `ui_test.py`
- [x] **B6 会话与购物车保留**：刷新购物车保留；切换桌台不串车（ADR-0003）— 浏览器探针（刷新后 ¥5 保留）+ pytest 会话隔离用例
- [x] **B7 下单确认**：就餐人数默认 1（1–99 校验）、备注 ≤ 200 字限流；明细含规格文本（F-W007）— `ui_test.py`（默认值由 `checkout_test.dart` 覆盖）
- [x] **B8 提交订单**：成功进入状态页；`clientOrderNo` 重复提交不产生重复订单（F-W008）— `ui_test.py` + `smoke_test.py` [3]
- [x] **B9 状态轮询**：5s 自动刷新；到达终态停止轮询（F-W009/ADR-0002）— `ui_test.py`（接单/完成联动即轮询证据）+ `order_poller_test.dart`（切后台暂停）
- [x] **B10 呼叫 / 结账**：呼叫服务与一键结账成功提示；冷却中提示（1007）（F-W013）— `ui_test.py` + 浏览器探针（订单页结账按钮 + 提示）
- [x] **B11 用餐方式（M2，开关默认开）**：扫码先选堂食 / 打包；堂食全流程执行；打包单不占桌台由 `test_customer_takeaway.py` + `dining_mode_test.dart` 覆盖（F-W015）— `ui_test.py` 步骤 1

### C 两端闭环（商家操作 → 顾客可见）

- [x] **C1 商家登录与订单**：manager 登录工作台，看到顾客提交的新订单（F-M003）— `ui_test.py`
- [x] **C2 接单联动**：接单后顾客状态页变「制作中」，无需手动刷新（F-W009 联调验收）— `ui_test.py` 自商家请求成功响应起 10 秒内断言，在隔离本机环境通过；现场网络及真实设备待自行验证。
- [x] **C3 拒单联动**：拒单（必填原因）后顾客状态页展示原因（F-W009 / 商家端 FR-M05）— 浏览器探针（「食材售罄，今日无法制作」展示于状态页）
- [x] **C4 完成联动**：完成后顾客页展示「祝您用餐愉快」与再点一些入口；轮询停止（F-W009/F-W010）— `ui_test.py` 自完成请求成功响应起 10 秒内断言通过。
- [x] **C5 菜单联动**：商家售罄某菜后顾客端菜单与卡片同步（实测瞬时生效，远小于 10s）（商家端 FR-M08 链路、F-W003）— `smoke_test.py` [7] + 浏览器探针
- [x] **C6 桌台码重生成**：重生成后旧码失效（4041）、新码扫码进入（F-M005）— 浏览器探针（旧 `t-p7q8r9` 失效、新码会话成功）
- [x] **C7 金额一致**：顾客订单金额 = 商家订单金额 = Σ(规格实际单价 × 数量)，全程整数分 — `ui_test.py`（¥10）+ `smoke_test.py` [3] 服务端金额断言 + 统计页客单价 ¥10
- [x] **C8 菜单信息联动**（2026-11-06 追加轮，F-M013 / [ADR app-0005](../../adr/app-0005-qr-menu-customer-web.md)）：商家端改菜名与价格后顾客端 `GET /api/v1/menu` 返回新值，与商家端所管数据一致（≤10s 口径，实测瞬时）— `test_merchant_menu_browser.py`（C8 断言）
- [x] **C9 图片相对路径联动**（2026-11-06 追加轮，F-M013）：商家端上传新图后菜品 `image` 为 `/uploads/…` 相对路径，顾客端菜单数据含该路径且图片请求 200；相对路径在顾客 Flutter 页的渲染由 B1 种子图断言证明同机制 — `test_merchant_menu_browser.py`（C9 断言）

### D 异常与边界

- [x] **D1 无效码**：访问 `/t/badcode` 显示友好错误页与「重新扫码」（F-W001）— 浏览器探针（选用餐方式后报「桌台码无效」+ 重新扫码）
- [x] **D2 门店未营业**：商家关店后顾客仍可浏览菜单，提交被拦截提示 1002（F-W001/F-W008）— `smoke_test.py` [12] + 浏览器探针（提交出现「门店未营业」提示）
- [x] **D3 售罄 / 规格失效拦截**：售罄菜提交被 1001 拦截；所选规格被调整提交被 1005 拦截并引导重选（F-W006/F-W008/F-W014）— `smoke_test.py` [3] + `test_customer_takeaway.py`
- [x] **D4 会话失效**：tableToken 失效（401x）自动重建并重放一次，购物车不丢（ADR-0003）— `test_customer_takeaway.py::test_expired_session_renews…` + `session_interceptor_test.dart`
- [x] **D5 网络异常**：断网时统一提示与重试入口，不白屏（F-W012）— 浏览器探针（离线后错误态 + 重试；页面壳刷新依赖在线为 D6 既定口径）+ `errors_describe_test.dart`

### E 自动化资产

- [x] **E1** `flutter analyze` 0 issue、`flutter test` 全绿（75 用例；config / semantics 改动后回归）
- [x] **E2** `test_customer_web_entry.py`（新增）：`/t/` 托管、SPA fallback、根级资产、无构建引导页、旧 H5 残留检查、路径穿越防护
- [x] **E3** 后端全量 pytest 通过（107 passed, 1 skipped；含改用烧烤数据集的 checkout / payment / store_manual 用例与统一商家账号用例）
- [x] **E4** `smoke_test.py` 49/49：QR url 含 `/t/{code}`、PNG magic bytes、统一商家账号与测试员隔离、skuId 下单
- [x] **E5** `ui_test.py` 顾客段（重写）：Flutter semantics DOM 驱动全流程 + 截图 + 控制台无报错（外部图床 CORS 回退不计）；商家段回归（登录 / 接单 / 菜品 / 桌台二维码 / 统计）

## 6. 执行记录

| 日期 | 执行人 | 用例范围 | 结果 | 遗留问题 |
| --- | --- | --- | --- | --- |
| 2026-11-06 | ZCode（自动化）+ 维护人待复核 | A1–A5、B1–B11、C1–C7、D1–D5、E1–E5 | 自动化全通过：pytest 107 passed / smoke 49/49 / flutter analyze 0 issue + flutter test 全绿 / ui_test 全流程无控制台报错 / 浏览器探针 10 项（A3/B6/B10/C3/C5/C6/D1/D2/D5）通过 | ① 真机扫码（A5 后半段）与真实打印二维码人工复核待维护人执行；② 商家端 Flutter App（F-M001～M008）仍为 H5 参考实现，未在 Flutter 端落地；③ 收款监听（F-M012）真实到账待验收；④ B5 移除/清空、B7 默认值、B9 切后台暂停由 widget 单测覆盖，未在浏览器探针中重复执行 |
| 2026-11-06 | ZCode（自动化）+ 维护人待复核 | C8–C9（追加轮：[桌台码与菜单页接入顾客端 Web](../changes/app/008-桌台码与菜单页接入顾客端Web页面.md)，[ADR app-0005](../../adr/app-0005-qr-menu-customer-web.md)） | `test_merchant_menu_browser.py` 通过（含 C8/C9 新断言）、`test_merchant_tables_browser.py` 通过、`smoke_test.py` 49/49、pytest 117 passed / 2 skipped / 3 subtests | ① 真机扫码人工复核沿用首轮待办；② 历史已存绝对 URL 图片不迁移，部署需保证其主机可达（`PUBLIC_BASE_URL`）；③ `web/` 无改动，相对路径渲染沿用 B1 证据 |
| 2026-11-06 | ZCode（自动化复验）+ 维护人待复核 | F-M013 非真机验收核销复验（[F-M013](../features/app/f-m013-qr-menu-web-integration.md)）：A5 契约（smoke [9]）、B1/B2 展示（`ui_test.py` 步骤 1–2）、C5/C8/C9、C6 重生成（`test_merchant_tables_browser.py`） | 隔离临时数据库：`smoke_test.py` 49/49；`ui_test.py` 独立隔离库全流程通过、无控制台报错；`test_merchant_tables_browser.py`、`test_merchant_menu_browser.py` 通过 | 真机扫码人工复核沿用首轮待办 |

发现缺陷回写 [变更详情](../changes/web/2026-11-06-扫码入口切换FlutterWeb构建并完成两端联调.md) 并走两端 changes 流程。

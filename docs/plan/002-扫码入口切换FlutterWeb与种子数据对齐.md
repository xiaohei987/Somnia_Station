# 扫码入口切换 Flutter 顾客端 Web + 种子数据以 web 端为准：ADR + Spec + 两端联调

## Context（背景与目标）

现状：桌台二维码（商家端 f-m005 生成，URL 为 `{base}/t/{tableCode}`）扫码进入的是后端托管的 H5 原型页；`web/`（Flutter 顾客端）功能完整、具备 `/t/{tableCode}` 深链（go_router + path URL，ADR-0003），但无人托管其构建产物；菜品详情页复用 `GET /api/v1/menu` 的 `dishById`，字段兼容但未实测；且两端演示数据不一致——后端种子是 18 道中餐（水煮鱼/宫保鸡丁，图片全空、无规格），web 端 mock 是 52 道烧烤（香菜牛肉…，含辣度规格、售罄样例、22 张本地图 + 30 张 https 直链图）。

**用户决策**：① 扫码入口 = web/ 构建的 Flutter 页面；② 旧 H5 顾客页**彻底删除**；③ 菜品详情页一并联调；④ **菜单/图片等演示数据以 web 端（mock_adapter.dart）为准**，后端种子对齐；⑤ ADR/spec 写清顾客端（web）↔ 商家端（app）↔ 后端两端联调契约。

## 一、种子数据对齐（以 web 端数据为准）

**`app/backend/somnia/seed.py` 重写**（数据源 = `web/lib/core/mock/mock_adapter.dart:351-592`，逐项一致）：
- 门店：名称 `XX 烧烤`、公告 `今日推荐：香菜牛肉 / 掌中宝 / 烤韭菜；本店支持线下收款`（后端专有字段 openTime/themeColor/paymentMode 保留）。
- 分类 5 个：c01 牛羊猪肉串 / c02 鸡鸭串 / c03 海鲜鱼串 / c04 蔬菜菌菇 / c05 主食小吃（sort 1-5）。
- 菜品 52 道 d3001–d3052：名称/价格（分）/描述（含空串）/月销/排序/状态与 mock 完全一致；**售罄仅 d3032 干鱿鱼**。
- 规格与 SKU：全部 52 道带辣度组 `sg-spicy`（不辣/微辣/中辣，价差 0）+ 3 个单选 sku `<dishId>-bland|-mid|-hot`（满足 `specs.py` required 组校验），F-W014 规格演示在真实后端成立。
- 图片：`image` 字段**原样采用 mock 值**——22 个本地图 `/images/menu/<name>.jpg` + 30 个 https 直链；不再置空。
- 桌台：**保持现有 6 张不动**（t-a1b2c3=3号桌 已与 mock 对应；t-01..t-08/t-closed 等是 mock 专属演示行为，不在后端复刻——ADR/changes 中说明理由：桌台属商家管理数据，且现有编码被大量测试与已打印二维码依赖）。
- `seed_tester()`（测试员隔离门店）改用同一套 52 道数据（monthly_sales=0、随机 id 保持隔离），符合"店长/测试员页面保持一致"约定。

**图片托管链路**：Flutter 构建会把模板目录 `web/web/images/menu/*` 原样拷入 `build/web/images/`，sync 脚本整目录拷贝后，后端新增 `/images/{path}` 静态路由即可让种子的 `/images/menu/beef1.jpg` 同源可访问；`flutter run` 开发模式由 dev server 自带提供——两端行为一致，字段值与 mock 完全相同。商家 H5 的菜品图同样受益（同源）。

**重建数据库**：seed 仅在全新库生效 → 停服后删除 `app/backend/data/somnia.db*`，`python run.py` 自动重建（本地旧演示数据会被重置，交付时说明）。

**受影响测试修复**：`tests/test_checkout_domain.py`、`test_checkout_api.py`、`test_simple_payment_codes.py`、`test_store_manual.py` 引用旧菜品/店名 → 改用新数据（香菜牛肉 d3001 等）或动态取首菜；`ui_test.py` 顾客段用"第一个加购按钮"不断言菜名，无需改名；其余全量 pytest 回归。

## 二、扫码入口切换（代码）

### Flutter（web/）
- `web/lib/core/config/app_config.dart`：API 地址策略——`API_BASE_URL` 非空用之；为空且 `API_MOCK=true` 走 mock；为空且 Web 平台**默认同源**（`Uri.base.origin`），托管构建免配置免 CORS。`static const fromEnvironment` 改 `static final`（grep 确认无 const 上下文引用）。
- `web/lib/main.dart`：`SemanticsBinding.instance.ensureSemantics()`——无障碍 + 让 CanvasKit 页面产生可被 Playwright 查询的 `flt-semantics` DOM（供 ui_test 驱动）。
- `web/start_web.bat`（本地不入库）：mock 演示行加 `--dart-define=API_MOCK=true`；`web/README.md` 更新命令。

### 后端（app/backend）
- 新增 `app/backend/scripts/sync_flutter_web.py`：`web/build/web` → `app/backend/static/flutter/`（整目录，**跳过 flutter_service_worker.js** 避免与商家 `/sw.js` 根作用域冲突）；`.gitignore` 加 `app/backend/static/flutter/`。
- `somnia/main.py`：删 `CUSTOMER_INDEX` H5 兜底；`/t/{table_code}` 返回 `static/flutter/index.html`（no-cache）；新增 `/t/{table_code}/{rest:path}` SPA fallback（子路由刷新可恢复）；新增根级资产路由 `/main.dart.js`、`/flutter_bootstrap.js`、`/flutter.js`、`/version.json`、`/assets/{path}`、`/canvaskit/{path}`、`/images/{path}`；构建缺失时 `/t/*` 返回 503 引导页（提示先 build+sync）。二维码 URL 逻辑（`_dining_url`/`client_base_url`/落地页）不动。
- 删除 `static/customer/`（app.js/index.html/style.css）；清理 `static/sw.js`/`pwa.js` 中 `/t/*` 顾客缓存逻辑（保留商家 /m/ PWA），防 SW 缓存陈旧 Flutter index。

### 测试
- 新增 `tests/test_customer_web_entry.py`（TestClient）：无构建→503 引导页；临时 flutter 目录→ index/SPA fallback/根资产/`/images` 可取、缺失资产 404。
- 重写 `tests/ui_test.py` 顾客段：`flt-semantics` DOM 驱动（进店→菜品详情→加购→下单+截图+控制台报错捕获）；若语义选择器实测不稳，降级为启动冒烟+截图，点击链路由联调浏览器实测兜底（交付如实说明）。商家段（H5 DOM）保留。

## 三、文档（ADR + Spec + 两端登记）

**ADR `web/docs/adr/0004-scan-entry-flutter-web.md`**（顺延编号，含候选对比表）：D1 入口=Flutter 构建；D2 后端同源托管；D3 保留 `/t/{tableCode}`+根级资产+SPA fallback；D4 同源 API 默认+`API_MOCK` 开关；D5 旧 H5 彻底删除；D6 不同步 Flutter SW（离线后续）；D7 semantics；**D8 演示数据集以顾客端 mock 为准、后端种子对齐**（对比：沿用后端旧数据/双数据源）。**专设「两端联调契约」章节**：商家端 f-m005 二维码 `{base}/t/{code}`（`/merchant/tables/{id}/qrcode*`）→ 扫码进 Flutter 页 → `POST /api/v1/sessions`（tableToken，ADR-0003）→ `GET /api/v1/menu`（52 道烧烤、金额整数分、camelCase）→ 菜品详情 dishById（specs/skus 加价，F-W005/F-W014）→ `POST /api/v1/orders` → 商家工作台接单 → 顾客 `GET /api/v1/orders/{id}` 5s 轮询（ADR-0002）。`web/docs/adr/README.md` 加索引。

**Spec**：`f-w001-scan-enter.md`（进入页=Flutter 构建同源托管；验收补真机扫码/子路径刷新恢复/无 H5 残留；状态→已实现）；`f-w005-dish-detail.md`（真实数据联调验收：价格分→元、月销、售罄拦截、辣度规格加价）；`f-w009-order-status.md` 补商家接单联动验收（若无）；`f-w002/f-w003/f-w014` 若提及旧演示菜品名则同步；features/README 状态列。`web/docs/spec/api/menu.md` 示例 JSON 换烧烤数据集并注明权威数据源。
**登记**：`web/docs/spec/changes/`（README 表 + 详情文件 `2026-11-06-扫码入口切换FlutterWeb构建并完成两端联调.md`）；`app/backend/docs/spec/changes.md`；`app/docs/spec/changes/README.md` + `f-m005-tables.md` 一句说明（QR 打开页=Flutter 顾客端，URL 约定不变）。
**示例/部署文档清扫**：`app/backend/docs/deploy-on-phone.md`（"18 道菜"→52 道）、`app/backend/docs/spec/api/auth.md`/`menu.md`/`stats.md` 示例店名菜名换新数据集；`app/backend/README.md`、`install-package.md`、根 `README.md` 补 build+sync 步骤、删顾客 H5 描述；实现时全库 grep 旧菜名兜底清扫。

## 四、联调执行（端到端）

1. `cd web && flutter analyze && flutter test`（17 文件全绿，config/semantics 改动破坏则修复）。
2. `flutter build web` → `python app/backend/scripts/sync_flutter_web.py` → 清理 sw.js/pwa.js、删 `static/customer/`。
3. 重写 `seed.py` → 停服删 `data/somnia.db*` → `python run.py` 重建 → 修复 4 个引用旧数据的测试 → **全量 pytest** + `smoke_test.py`（live）+ 重写后 `ui_test.py`。
4. **浏览器两端联调实测**（browser-use 截图）：
   - 顾客：`/t/t-a1b2c3` → Flutter 菜单页加载"XX 烧烤"52 道烧烤菜（本地图与 https 图均渲染）→ **菜品详情**（香菜牛肉价格/月销/辣度规格加价、干鱿鱼售罄置灰拦截）→ 加购 → 确认 → 提交订单；
   - 商家：`/m/` manager 登录 → 看到顾客新订单 → 接单；
   - 顾客：订单状态页 5s 轮询内变已接单；
   - 落地页 `/` 与商家 QR 弹窗 URL 均 `{base}/t/{code}` 且进入 Flutter 页；控制台无报错。
5. `.gitignore` 登记产物；`git status` 核对无构建产物/DB 误提交。

## 五、验证与交付说明

- 如实汇报：flutter analyze/test、全量 pytest、smoke/ui_test、浏览器 E2E 截图链路（顾客下单↔商家接单↔状态轮询）、菜单 API 返回 52 道+图片可访问。
- 已知限制如实说明：部署强依赖 Flutter 构建（无构建时 /t/ 引导页）；顾客端无离线 SW；本地库需重建（旧演示数据重置）；若 ui_test 语义选择器不稳则顾客段降级为启动冒烟、链路由联调实测兜底。

## 关键文件清单

| 类型 | 文件 |
| --- | --- |
| 新增 | `web/docs/adr/0004-scan-entry-flutter-web.md`、`app/backend/scripts/sync_flutter_web.py`、`app/backend/tests/test_customer_web_entry.py`、`web/docs/spec/changes/2026-11-06-*.md` |
| 重写 | `app/backend/somnia/seed.py`（52 道烧烤数据集）、`app/backend/tests/ui_test.py` 顾客段 |
| 修改 | `web/lib/core/config/app_config.dart`、`web/lib/main.dart`、`app/backend/somnia/main.py`、`static/sw.js`/`pwa.js`、4 个旧数据测试、f-w001/f-w005/f-w009 等及 features README、两端 changes 索引、f-m005、后端 changes.md、`web/docs/spec/api/menu.md`、`app/backend/docs/spec/api/{auth,menu,stats}.md`、各 README/部署文档、`.gitignore`、`web/start_web.bat` |
| 删除 | `app/backend/static/customer/`（app.js、index.html、style.css）、本地 `data/somnia.db*`（重建） |
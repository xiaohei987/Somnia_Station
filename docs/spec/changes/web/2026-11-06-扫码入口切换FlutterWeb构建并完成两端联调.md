# 2026-11-06：扫码入口切换 Flutter Web 构建并完成两端联调（已实施，联调核销）

> **实施状态（2026-11-06 更新）**：下方「代码实施清单」已全部落地并通过自动化验收
> （pytest 107 passed / smoke 49 项 / flutter analyze 0 issue + flutter test 全绿 /
> ui_test 全流程无控制台报错），联调用例 A–E 核销记录见
> [两端联调清单](../../integration/README.md) 执行记录表。真机扫码人工复核项待维护人执行。

## 结论

维护人确认（参与人：xiaohei987）：

1. **扫码入口 = `web/`（Flutter 顾客端）构建的 Web 页面**。桌台二维码（商家端 F-M005 生成，`{base}/t/{tableCode}`）扫码后直接进入顾客端 Flutter Web 应用，不再进入后端托管的原型 H5；旧 H5 顾客页（`app/backend/static/customer/`）**彻底下线删除**。
2. **菜品详情页（F-W005）一并纳入真实后端联调**：不新增详情接口，复用 `GET /api/v1/menu` + `dishById` 客户端定位。
3. **演示数据（菜单 / 分类 / 图片 / 规格 / 月销 / 售罄样例等）以顾客端 mock（`web/lib/core/mock/mock_adapter.dart`）为唯一权威**，后端种子数据对齐：XX 烧烤 + 5 分类（牛羊猪肉串 / 鸡鸭串 / 海鲜鱼串 / 蔬菜菌菇 / 主食小吃）+ 52 道菜品（d3001–d3052，金额整数分）+ 全量辣度规格（零差价）+ 售罄样例干鱿鱼 d3032；本地图 `/images/menu/…` 随构建产物由后端同源提供，https 直链原样使用。桌台不迁移（mock 的 t-01..t-08 等为 mock 专属演示，后端保持现有 6 桌编码）。

完整决策记录见 [ADR-0004](../../../adr/web-0004-scan-entry-flutter-web.md)（D1–D8 及两端联调契约）。

## 两端联调契约（摘要）

商家端二维码 → 顾客扫码进 Flutter 页 → `POST /api/v1/sessions`（tableToken，ADR-0003）→ `GET /api/v1/menu`（商家端 F-M004 维护，金额整数分、camelCase、specs/skus）→ 菜品详情 `dishById`（F-W005/F-W014）→ `POST /api/v1/orders` → 商家工作台接单 / 拒单（F-M003）→ 顾客 `GET /api/v1/orders/{id}` 5s 轮询（ADR-0002）反映状态 → 呼叫 / 一键结账（F-W013 ↔ F-M008）。

## 本次文档变更

| 文档 | 变更 |
| --- | --- |
| [ADR-0004](../../../adr/web-0004-scan-entry-flutter-web.md) | 新建（状态已接受）：D1 入口=Flutter 构建、D2 后端同源托管、D3 保留 `/t/` 深链 + 根级资产 + SPA fallback、D4 同源 API 默认 + `API_MOCK` 开关、D5 删除旧 H5、D6 暂不启用 SW、D7 启用 semantics、D8 演示数据以顾客端 mock 为准；附两端联调契约 |
| [adr/README](../../../adr/README.md) | 索引补 ADR-0004 |
| [f-w001-scan-enter](../../features/web/f-w001-scan-enter.md) | 进入页 = Flutter 构建同源托管；托管与构建边界、真机扫码 / 子路径刷新 / 引导页验收项；状态 → 已确认（联调验收待实施） |
| [f-w005-dish-detail](../../features/web/f-w005-dish-detail.md) | 真实后端联调口径与验收（分→元、月销、售罄 d3032、辣度零差价、图片加载）；状态 → 已确认（联调验收待实施） |
| [f-w009-order-status](../../features/web/f-w009-order-status.md) | 补两端联调验收（商家接单后一个轮询周期内可见）；状态 → 已确认（联调验收待实施） |
| f-w006 / f-w007 / f-w014 | 示例菜名「水煮鱼（中辣 / 大份）」等对齐烧烤数据集（香菜牛肉（中辣）），机制描述不变 |
| [两端联调清单](../../integration/README.md) | 新建（状态待执行）：环境准备、演示数据口径、接口契约核对表、联调用例 A–E（入口托管 / 顾客端全流程 / 两端闭环 / 异常边界 / 自动化资产）、执行记录表 |
| [features/README](../../features/web/README.md) | F-W001 / F-W005 / F-W009 状态列同步 |

## 代码实施清单（2026-11-06 已实施）

1. ✅ 后端：`/t/*` 返回 Flutter 构建入口 + SPA fallback；根级静态路由（`main.dart.js` / `flutter_bootstrap.js` / `assets/` / `canvaskit/` / `images/` / `icons/` 等）；构建缺失时返回引导页；同步脚本 `app/backend/scripts/sync_flutter_web.py`（`web/build/web` → `static/flutter`，跳过 `flutter_service_worker.js`）；删除 `static/customer/`；`sw.js` 清理顾客缓存逻辑并升版 v30（顾客端请求不缓存，D6）；`.gitignore` 登记 `app/backend/static/flutter/`。
2. ✅ 顾客端：`app_config` 同源默认 + `API_MOCK` 显式开关（D4）；`main.dart` Web 平台启用 semantics（D7）；开发命令同步（`start_web.bat` / `web/README.md`）。
3. ✅ 后端种子：`seed.py` 按 D8 重写（XX 烧烤 52 道烧烤数据集 d3001–d3052 + 全量辣度规格零差价 + 售罄样例干鱿鱼 d3032）；本地库重建；修复引用旧数据集的测试（checkout / payment / store_manual / takeaway / tester 等，改带 `skuId` 下单）；`ui_test.py` 顾客段重写为 Flutter semantics DOM 驱动。
4. ✅ 文档同步：`docs/spec/api/`（menu / orders / auth / stats 示例换烧烤数据集与 XX 烧烤店名，menu 补 `GET /tables` 选桌列表）；`deploy-on-phone.md` / `install-package` 相关 README（build + sync 部署步骤、移除顾客 H5 描述）；商家端 F-M005 接口口径未变。
5. ✅ 附带补齐：`GET /api/v1/tables` 选桌列表端点（web-table.md 2026-11-02 契约此前未落地后端）；关键交互控件（步进器 / 加购钮 / 购物车钮）补 `Semantics`（D7 可访问性 + 自动化锚点）。

## 验收（已核销 2026-11-06）

完整核销清单见[两端联调清单](../../integration/README.md)（A–E 共 28 项，含执行记录表）。要点：

- ✅ 扫商家端二维码进入 Flutter 顾客端页面；`/t/{code}/…` 子路径刷新可恢复；无 H5 残留入口。
- ✅ 菜单页展示 52 道烧烤菜（本地图与 https 图均可渲染，失败回退占位）；菜品详情（香菜牛肉）价格 / 月销 / 辣度规格正确；干鱿鱼售罄置灰。
- ✅ 顾客下单 → 商家工作台接单 → 顾客订单状态页一个轮询周期内状态变化（拒单原因 / 完成语同样联动）。
- ✅ `flutter analyze` / `flutter test` 全绿；后端相关 pytest 通过；`smoke_test.py` / `ui_test.py` 通过。

# F-M013：桌台码与菜单页接入顾客端 Web 页面

> 上游：[US-M004](../../../../docs/prd/prd-merchant-app.md)、[US-M005](../../../../docs/prd/prd-merchant-app.md)、FR-M08/FR-M11/12｜[ADR app-0005](../../../adr/app-0005-qr-menu-customer-web.md)｜状态：已实现（非真机验收完成 2026-11-06；2026-12-11 真机复核：桌台码指向新地址、二维码下载与换码、顾客菜单与商家改菜同步（4.2 秒内）通过；真机扫码人工复核仍未执行，顾客端按用户确认不单独测）

## 流程与规则

- **二维码页契约**：商家端桌台 tab 二维码弹窗（生成 / 下载 / 重生成，流程见 [F-M005](f-m005-tables.md)）内容固定 `{base}/t/{tableCode}`，扫码打开的是 `web/` 工程构建的顾客端 Flutter Web 页面（后端同源托管）。商家端不托管、不内嵌任何顾客页面；base 必须顾客设备可达，检测到回环地址时页面提示。
- **菜单数据契约**：顾客端菜单页（分类 / 菜名 / 描述 / 价格 / 月销 / 售罄 / 规格）的数据全部来自 `GET /api/v1/menu`，无本地硬编码；商家端菜品管理（[F-M004](f-m004-menu.md)）写后端统一库，商家改菜名、价格、分类、状态在下一次顾客请求即生效（≤10 秒口径，实测瞬时）。商家端列表额外含下架菜品，属展示口径差异，非数据差异。
- **图片契约**：菜品图片上传走 `POST /api/v1/merchant/uploads`，商家端保存响应的 `path`（相对路径 `/uploads/…`），与种子图 `/images/menu/…` 同形态；顾客端同源加载，任意部署地址可达。历史已存的绝对 URL 不迁移，按原值展示，部署需保证其主机可达（`PUBLIC_BASE_URL`）。
- 演示数据权威口径沿用 web-0004 D8：以顾客端 mock 为准，商家端管理界面与文档示例对齐。

## 验收

- [x] 扫描商家端二维码（或打开码内 URL）进入顾客端菜单页，分类、菜名、价格、售罄与商家端所管数据一致。（非真机：二维码 URL 契约 `smoke_test.py`[9]；页面展示 `ui_test.py` 步骤 1–2；2026-11-06 隔离库复验通过；真机扫码复核沿用联调清单待办）
- [x] 商家端改菜名与价格后，顾客端 `GET /api/v1/menu` 返回新值。（非真机：`test_merchant_menu_browser.py`，联调用例 C8）
- [x] 商家端上传新图后菜品 `image` 为 `/uploads/…` 相对路径，顾客端菜单数据含该路径且图片请求 200。（非真机：`test_merchant_menu_browser.py`，联调用例 C9；相对路径在顾客 Flutter 页渲染由 `ui_test.py` 种子图断言（B1）证明同机制）
- [x] 售罄联动与售罄/下架禁止下单。（非真机：`test_merchant_menu_browser.py`、`smoke_test.py`[7]，联调用例 C5）
- [x] 二维码重生成旧码失效、新码可用。（沿用 [F-M005](f-m005-tables.md) 验收，`smoke_test.py` / `test_merchant_tables_browser.py`；2026-11-06 复验通过，旧码失效/新码下单有效由 `test_merchant_tables_browser.py` 断言）

依赖：[商家菜单接口](../../api/backend-merchant.md)、[菜单与桌台接口](../../api/backend-menu.md)、[两端联调清单](../../integration/README.md)、[ADR web-0004](../../../adr/web-0004-scan-entry-flutter-web.md)。

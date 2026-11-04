# 后端 · 变更文档（Changes Log）

> 用途：记录后端文档（接口文档、数据模型、ADR）与接口契约的所有变更。**凡修改即登记。**

## 登记规则

1. 谁改谁登记，先登记后合并（PR 内完成）；
2. 「变更内容」写清楚改了什么 + 为什么；「影响范围」写清楚波及哪些端（web / app / backend）与哪些接口；
3. 破坏性变更（字段删改、路径调整、状态机变动、错误码语义变化）必须在团队群同步并 @ 两端负责人。

## 变更记录

| 日期 | 变更内容 | 原因 | 影响范围 | 提出人 |
| --- | --- | --- | --- | --- |
| 2026-11-01 | 初始化后端文档体系：ADR-0001（技术栈与 Q1/Q3/Q4/Q5/Q7 落地口径）、`spec/api/*`（正式接口文档）、`spec/data-model.md`、`deploy-on-phone.md` | 接口草案需落到可实现、可联调的契约 | 全部后端文档 | — |
| 2026-11-01 | 后端 MVP 实现完成：顾客桌台会话 + 菜单 + 下单 + 订单状态、商家登录 + 订单流转 + 菜品/分类/桌台/门店 + 统计 + 呼叫服务 + 图片上传 + 事件轮询/SSE | 打通两端真实流程，供 Flutter 端按契约开发 | backend 全量接口；web/app 可开始对接 | — |
| 2026-11-01 | 接口契约细化：下单增加幂等键 `clientOrderNo`；新增 `GET /merchant/orders/summary`、`POST /merchant/orders/{id}/confirm-payment`、`GET /merchant/orders/events` 游标语义、`GET /system/addresses`、二维码 `?base=` 覆盖与 PNG/SVG 直出 | 弱网重试防重复下单（FR-W12）、页签角标（US-M003）、手机扫码地址可配置 | web、app、backend | — |
| 2026-11-01 | 明确「出餐完成不自动释放桌台」；营收口径 = 收款确认券；`pending_pay` 超 15 分钟自动取消 | 对应 PRD §4 主流程、M-Q3、状态机超时分支 | app（订单/桌台操作）、backend | — |
| 2026-11-01 | 新增打包与分发能力：`release/SomniaStation-Setup-0.1.0.exe`（Windows 安装包，含开机自启/防火墙/卸载/静默参数）与 `release/SomniaStation-portable-0.1.0.zip`（绿色版）；冻结版入口 `packaging/server_entry.py`（数据/静态目录按 exe 位置解析，端口占用自动顺延，`--stop` 停止） | 门店要能"双击即用"，不能要求装 Python；新增 [`../install-package.md`](../install-package.md) | backend 打包产物、部署方式 | — |
| 2026-11-01 | 前端支持 PWA：`/static/merchant.webmanifest`、`/sw.js`（仅缓存页面壳，`/api/*` 不缓存）、`/static/pwa.js`（安装引导）、图标 `static/icons/*`；`GET /sw.js` 置于根路径以获得全站 scope | 手机端要能"装到桌面"（店员每天用），且弱网/断网仍能打开工作台 | app（工作台安装体验）、web（图标与 SW 注册） | — |
| 2026-11-01 | 修复安装程序界面在高 DPI 缩放下底部按钮被日志区挤出窗口的问题：改用 grid 布局（日志行可伸缩、按钮行固定）、窗口尺寸按内容+屏幕+DPI 自适应、小于 768p 时自动压缩日志行数；新增 `SOMNIA_INSTALLER_SELFTEST` 自检与 `%TEMP%\somnia-installer.log` 崩溃日志 | 用户实测 150% 缩放下看不到「开始安装」按钮 | `packaging/installer.py`、安装包产物 | — |
| 2026-11-01 | 新增手机端 APK（源码 `app/backend/mobile/`，产物 `release/SomniaStation-1.0.0.apk`）：WebView 外壳 + `somnia://open?base=` 深链 + UDP 8123 自动发现；后端新增 `somnia/discovery.py` 与 `GET /download/SomniaStation.apk`，首页增加「装 App / PWA」两个入口二维码 | 店员手机上需要一个能安装的图标应用，且不想手输 IP | app（手机端交付形态）、backend（发现服务与下载路由） | — |
| 2026-11-01 | APK 在 Android 11 模拟器完成端到端验证：安装 → 深链 → 登录 → `window.confirm` 原生对话框 → 接单写入后端 → 页签切换；验证脚本与截图入库 | 交付前必须证明 APK 不只是「能编译」 | backend/mobile、docs/screenshots | — |
| 2026-11-04 | **目录重组**：后端整体由仓库根 `backend/` 迁入 `app/backend/`（`git mv` 保留历史），app 分支产物归位到商家端目录下；文档同步更新根 README 目录树与快速开始、本文档及各篇中的路径引用（`deploy-on-phone.md` / `install-package.md` / `data-model.md` / ADR-0001 / api README 内部链接深度 +1）、`.gitignore` 规则（`backend/*` → `app/backend/*`） | 维护人要求：app 分支合并产物应放在 `app/` 目录 | 全仓库路径引用（README、docs/prd、web/docs、app/docs、.gitignore）、本目录所有文档 | xiaohei987（用户指示）+ ZCode（执行） |

- 2026-11-04：新增商家可撤销会话、续期轮换及响应丢失重放恢复，保留旧 token 兼容；详见认证接口文档。
- 2026-11-04：商家订单列表增加 `pending_all` 组合筛选及稳定排序；事件游标返回最后一条已返回事件，避免超过批次上限时跳过事件。
- 2026-11-04：统计概览与趋势仅将已确认收款且未取消订单计入营收；日期参数校验无效日期及倒序区间。
- 2026-11-04：顾客订单支持 `diningType`、打包取餐号、规格组合和成交快照；商家菜品新增 `specs` / `skus` 配置，服务端校验组合并计算价格。呼叫服务按桌台及呼叫类型冷却，并返回冷却秒数；旧数据库启动时增量迁移新增字段。
- 2026-11-04：桌台会话凭 `previousToken` 续期并保留订单归属；商家菜品表单支持规格和可售组合，规格或价格更改需使用新的 SKU 编号。SQLite 共用连接的读写统一串行，防止并发请求互相提交或回滚事务。
- 2026-11-04：商家会话修复完成自动化端到端验收：单元/接口 18 项、H5 多标签浏览器（Web Locks 与 IndexedDB 回退）、Android 模拟器 WebView（登录/强杀重启/续期轮换丢响应恢复/在线离线退出）、同数据目录重启后旧凭据可续期，全部通过。`tests/test_merchant_android_webview.py` 改为自行 `pm clear` 并以全限定名 `am start` 拉起测试包（`com.somnia.station.test`，activity 为 `com.somnia.station.MainActivity`）；验收证据与测试 APK 一次性构建步骤见商家端变更登记 `app/docs/spec/changes/2026-11-04-修复商家登录反复过期.md`。

# Somnia Station

餐饮**堂食扫码点餐系统** —— 顾客扫桌台二维码，在手机浏览器中自助点餐下单；商家通过 App 实时接单，并一站式管理菜品、桌台、门店与营业数据。

> **当前进度：** PRD 已编写；**后端 MVP 已实现并跑通两端全流程（手机可直接用）**；顾客端（web）已完成 M1 开发——spec 拆解完毕、技术决策 ADR 已接受、Flutter Web 工程搭建完成并接入扫码入口；商家端（app）现有 Android WebView 外壳 + H5 工作台已实现登录、订单、菜单、桌台、结算、收款监听与 v1.3.0/v1.3.1 App 更新链路（技术选型见 `docs/adr/app-0002`，更新见 `docs/adr/app-0008`）。

## 产品组成

| 端 | 目录 | 形态 | 框架 | 使用者 |
| --- | --- | --- | --- | --- |
| 顾客端 | `web/` | 移动端 Web（浏览器 / 微信内置浏览器） | Flutter（统一） | 到店顾客 |
| 商家端 | `app/` | 移动 App（Android 优先，iOS 随后） | Flutter（统一） | 门店商家（统一商家账号，ADR-0003） |
| 后端 | `app/backend/` | 单进程服务（FastAPI + SQLite），自带顾客 H5 与商家工作台 | Python 3.8+ | — |

## 一分钟跑起来（手机可扫码使用）

本地开发机可双击根目录的 `start_all.bat`，同时启动后端及本地支付依赖、Android 模拟器商家 App 和顾客 Flutter Web。控制台会显示安装、编译进度，检查 App 进程与 Web 服务就绪后才报告成功；失败时保留日志路径。顾客开发页固定为 `http://127.0.0.1:18081`，就绪后自动打开默认浏览器，再次运行可复用已有 Web 服务。`start_all.bat stop` 停止开发服务。此入口及其 PowerShell 辅助脚本为本地调试工具，不随仓库分发。

模拟器安装的是独立包名 `com.somnia.station.local` 的 **Somnia Dev**，使用当前源码构建并连接本机可信 HTTPS。它与发布版并存，不卸载旧 App；首次使用需重新登录，需要通知监听时需单独授权。Web 使用 Flutter `web-server` 模式，源码断点调试需安装 Dart Debug 扩展或按顾客端 README 使用 Chrome / Edge 调试模式。

```bash
cd app/backend
pip install -r requirements.txt
python run.py          # 手机同一 Wi-Fi，打开终端打印的 http://<电脑IP>:8000/m/
```

门店电脑上不装 Python 也行：双击 `app/backend/release/SomniaStation-Setup-0.1.0.exe` 安装（桌面图标 + 开机自启 + 防火墙 + 可卸载），或解压绿色版 zip 双击 `启动点餐系统.bat`。手机端把 `/m/` 「添加到桌面」即为 App 图标。

| 入口 | 地址 | 演示账号 |
| --- | --- | --- |
| 顾客点餐页 | `http://<电脑IP>:8000/t/t-a1b2c3` | 无需登录（桌台匿名会话） |
| 商家工作台 | `http://<电脑IP>:8000/m/` | 统一商家账号 `manager/manager123`（ADR-0003） |
| 接口文档 | `http://<电脑IP>:8000/api/docs` | — |

手机端细节与排查见 [`docs/deploy-on-phone.md`](docs/deploy-on-phone.md)；安装包、静默部署与商家 App 更新发布见 [`docs/install-package.md`](docs/install-package.md)（更新链路见 [F-M015](docs/spec/features/app/f-m015-app-update.md)）。

## 仓库结构

```
Somnia_Station/
├── README.md                    # 本文件
├── AGENTS.md                    # 项目文档索引与开发规范
├── docs/                        # 全部文档统一收纳（总索引见 docs/README.md）
│   ├── prd/                     # PRD：总体 / 顾客端 / 商家端 / 接口草案（所有下游文档的源头）
│   ├── spec/
│   │   ├── features/            # 功能规格：web/（顾客端 F-W0xx）、app/（商家端 F-M0xx + 规格总览）
│   │   ├── api/                 # 接口文档：backend-*（正式版，与代码一致）、web-*（顾客端草案）、app-integration（商家 App 集成约定）
│   │   ├── changes/             # 变更登记：web/、app/、backend.md（凡修改即登记）
│   │   ├── integration/         # 两端联调清单
│   │   └── data-model.md        # 后端数据模型（SQLite）
│   ├── adr/                     # 架构决策记录：web-/app-/backend- 前缀，编号按端独立递增
│   ├── plan/                    # 开发计划索引与历史归档
│   ├── test/                    # 自动化测试清单、实跑记录与回归指引（人工检查写在发布 / 部署检查表和计划里）
│   ├── deploy-on-phone.md       # 手机使用与部署指南
│   ├── install-package.md       # 安装包、静默部署与 App 更新发布
│   └── screenshots/             # 界面 / APK / 模拟器验收截图
├── scripts/                     # 发布工具（如 make_update_manifest.py）
├── web/                         # 顾客端（Flutter Web）
└── app/                         # 商家端 + 后端
    └── backend/                 # 后端（已实现 MVP，app 分支产物）
        ├── somnia/              # FastAPI 应用（routers / domain / db / security / qr）
        ├── static/              # 顾客端 Flutter 构建产物（flutter/，sync 脚本生成不入库）+ 商家工作台（merchant/）
        ├── scripts/             # sync_flutter_web.py：web/build/web → static/flutter
        ├── tests/               # pytest（单测/接口/浏览器）+ smoke_test + ui_test（无头浏览器界面测试）
        └── run.py               # 一条命令启动
```

## 文档体系与阅读顺序

1. **PRD**（`docs/prd/`）：产品需求总纲，先读总体 PRD，再读对应端 PRD；
2. **spec**（`docs/spec/`，按端分目录）：PRD 评审通过后拆解——
   - `features/web/`、`features/app/`：功能文档，把 FR-xx 拆成可开发、可验收的功能条目；
   - `api/`：接口文档（**正式版已落地：`docs/spec/api/` 的 `backend-*`**；顾客端草案为 `web-*`；草案源头见 `docs/prd/prd-api-draft.md`）；
   - `changes/`：变更文档（`web/`、`app/`、`backend.md`），**任何** PRD/spec/ADR 的修改都必须在此登记；
3. **ADR**（`docs/adr/`）：记录技术决策「为什么这样选」，文件名带端前缀。顾客端 web-0001（技术栈选型）、web-0002（订单状态刷新机制）、web-0003（桌台会话与鉴权处理）已 **Accepted**（2026-11-01）；商家端 app-0001 仍为 Proposed 待讨论；后端 backend-0001 已按 MVP 落地（Accepted，待评审）。
4. **test**（`docs/test/`）：自动化测试清单——覆盖点、运行方式、实跑记录与回归指引。人工检查（真机、部署后冒烟）写在[安装包文档](docs/install-package.md) §9.3 的发布检查表、[手机部署](docs/deploy-on-phone.md)和计划的「执行结果」里，不立用例文档。

流程约定：PRD 定稿 → 拆解 spec（features + api）→ ADR 评审通过 → 搭建工程开发。开发期间的需求/设计变更：先改 PRD 或 spec，再登记到 `docs/spec/changes/` 对应端日志。

## 协作约定

- 主分支 `main`；功能分支 `feature/<端>-<简述>`；文档分支 `docs/<简述>`；
- 提交信息前缀：`docs:` / `feat(web):` / `feat(app):` / `fix:` / `chore:`；
- 修改 PRD 或 spec 的合并请求必须同步更新对应端 `changes/`；
- 测试发现问题就修复：按[测试文档目录](docs/test/README.md)「缺陷修复约定」执行（修复 + 回归 + 能部署的及时部署复验；APK 发版另行安排）；
- 文档语言：中文。

## 当前进展

- [x] 仓库初始化（结构 + 文档规范）
- [x] PRD 编写（总体 / 顾客端 / 商家端 / 接口草案；v0.2：多规格进 M1、打包自取进 M2）
- [x] 后端选型与落地（`docs/adr/backend-0001`：FastAPI + SQLite 单机部署）
- [x] **后端 MVP 实现**：顾客扫码点餐 + 商家接单/菜品/桌台/门店/统计；pytest 107 passed、smoke 49/49、界面全流程通过
- [x] 正式接口文档（`docs/spec/api/` 的 `backend-*`），两端可按契约开发
- [x] 顾客端技术选型 ADR（`docs/adr/web-0001~0004` 已接受；0004 扫码入口 = Flutter Web 构建后端同源托管，2026-11-06）
- [ ] 技术选型讨论（商家端 `docs/adr/app-0001`）
- [x] spec 功能文档与接口文档拆解（顾客端 web：基于 PRD v0.2，F-W001~F-W015 + 接口文档，已实现并核销联调）
- [ ] spec 功能文档与接口文档拆解（商家端 app）
- [x] 搭建 Flutter 工程（顾客端 web：F-W001~F-W015 已实现，含 mock 模式与测试，2026-11-01）
- [x] **扫码入口切换 Flutter Web 构建并核销两端联调**（ADR-0004，2026-11-06：`/t/` 托管 + seed 烧烤数据集 + 旧 H5 下线 + 联调清单 A–E）
- [ ] 搭建 Flutter 工程（商家端 app）
- [ ] M2：在线支付、WebSocket 推送、多门店、后厨打印

## 远程仓库

- Gitee：<https://gitee.com/xiaoheiyaya/somnia_-station>（origin）

# Somnia Station

餐饮**堂食扫码点餐系统** —— 顾客扫桌台二维码，在手机浏览器中自助点餐下单；商家通过 App 实时接单，并一站式管理菜品、桌台、门店与营业数据。

> **当前进度：** PRD 已编写；**后端 MVP 已实现并跑通两端全流程（手机可直接用）**；顾客端（web）已完成 M1 开发——spec 拆解完毕（草案待评审）、技术决策 ADR 已接受（`web/docs/adr/0001~0003`）、Flutter Web 工程搭建完成（mock 模式可全流程验收）；商家端（app）处于需求文档阶段，技术选型待讨论（`app/docs/adr/0001`）。

## 产品组成

| 端 | 目录 | 形态 | 框架 | 使用者 |
| --- | --- | --- | --- | --- |
| 顾客端 | `web/` | 移动端 Web（浏览器 / 微信内置浏览器） | Flutter（统一） | 到店顾客 |
| 商家端 | `app/` | 移动 App（Android 优先，iOS 随后） | Flutter（统一） | 门店店员、店长 |
| 后端 | `app/backend/` | 单进程服务（FastAPI + SQLite），自带顾客 H5 与商家工作台 | Python 3.8+ | — |

## 一分钟跑起来（手机可扫码使用）

```bash
cd app/backend
pip install -r requirements.txt
python run.py          # 手机同一 Wi-Fi，打开终端打印的 http://<电脑IP>:8000/
```

门店电脑上不装 Python 也行：双击 `app/backend/release/SomniaStation-Setup-0.1.0.exe` 安装（桌面图标 + 开机自启 + 防火墙 + 可卸载），或解压绿色版 zip 双击 `启动点餐系统.bat`。手机端把 `/m/` 「添加到桌面」即为 App 图标。

| 入口 | 地址 | 演示账号 |
| --- | --- | --- |
| 桌台二维码总览 | `http://<电脑IP>:8000/` | — |
| 顾客点餐页 | `http://<电脑IP>:8000/t/t-a1b2c3` | 无需登录（桌台匿名会话） |
| 商家工作台 | `http://<电脑IP>:8000/m/` | 店长 `manager/manager123`、店员 `staff/staff123` |
| 接口文档 | `http://<电脑IP>:8000/api/docs` | — |

手机端细节与排查见 [`app/backend/docs/deploy-on-phone.md`](app/backend/docs/deploy-on-phone.md)；安装包与静默部署见 [`app/backend/docs/install-package.md`](app/backend/docs/install-package.md)。


## 仓库结构

```
Somnia_Station/
├── README.md                    # 本文件
├── docs/
│   └── prd/                     # 产品级共享文档（所有下游文档的源头）
│       ├── prd-overview.md      # 总体 PRD：背景、角色、全局流程、里程碑、开放问题
│       ├── prd-web-client.md    # 顾客端 Web PRD
│       ├── prd-merchant-app.md  # 商家端 App PRD
│       └── prd-api-draft.md     # 接口草案（后端选型确定后拆分为正式接口文档）
├── web/                         # 顾客端（Flutter Web）
│   └── docs/
│       ├── spec/
│       │   ├── features/        # 功能文档（由 PRD 拆解而来）
│       │   ├── api/             # 接口文档（正式接口见 app/backend/docs/spec/api/）
│       │   └── changes/         # 变更文档
│       └── adr/                 # 架构决策记录
├── app/                         # 商家端（Flutter App 暂无代码）+ 后端
│   ├── docs/
│   │   ├── spec/
│   │   │   ├── features/
│   │   │   ├── api/
│   │   │   └── changes/
│   │   └── adr/
│   └── backend/                 # 后端（已实现 MVP，app 分支产物）
│       ├── somnia/              # FastAPI 应用（routers / domain / db / security / qr）
│       ├── static/              # 顾客 H5（customer/）+ 商家工作台（merchant/）
│       ├── tests/               # 接口端到端测试 + 无头浏览器界面测试
│       ├── docs/
│       │   ├── spec/
│       │   │   ├── api/         # 正式接口文档（草案的下游落地）
│       │   │   ├── data-model.md  # 数据模型
│       │   │   └── changes.md     # 后端变更文档
│       │   ├── adr/             # 后端 ADR（0001 技术栈与部署形态）
│       │   ├── deploy-on-phone.md # 手机使用与部署指南
│       │   └── install-package.md # 安装包与静默部署
│       └── run.py               # 一条命令启动
```

## 文档体系与阅读顺序

1. **PRD**（`docs/prd/`）：产品需求总纲，先读总体 PRD，再读对应端 PRD；
2. **spec**（各端 `docs/spec/`）：PRD 评审通过后拆解——
   - `features/`：功能文档，把 FR-xx 拆成可开发、可验收的功能条目；
   - `api/`：正式接口文档（**已落地：`app/backend/docs/spec/api/`**；草案见 `docs/prd/prd-api-draft.md`）；
   - `changes/`：变更文档，**任何** PRD/spec/ADR 的修改都必须在此登记；
3. **ADR**（各端 `docs/adr/`）：记录技术决策「为什么这样选」。顾客端 0001（技术栈选型）、0002（订单状态刷新机制）、0003（桌台会话与鉴权处理）已 **Accepted**（2026-11-01）；商家端 0001 仍为 Proposed 待讨论；后端 `0001` 已按 MVP 落地（Accepted，待评审）。

流程约定：PRD 定稿 → 拆解 spec（features + api）→ ADR 评审通过 → 搭建工程开发。开发期间的需求/设计变更：先改 PRD 或 spec，再登记到对应端的 `changes/`。

## 协作约定

- 主分支 `main`；功能分支 `feature/<端>-<简述>`；文档分支 `docs/<简述>`；
- 提交信息前缀：`docs:` / `feat(web):` / `feat(app):` / `fix:` / `chore:`；
- 修改 PRD 或 spec 的合并请求必须同步更新对应端 `changes/`；
- 文档语言：中文。

## 当前进展

- [x] 仓库初始化（结构 + 文档规范）
- [x] PRD 编写（总体 / 顾客端 / 商家端 / 接口草案；v0.2：多规格进 M1、打包自取进 M2）
- [x] 后端选型与落地（`app/backend/docs/adr/0001`：FastAPI + SQLite 单机部署）
- [x] **后端 MVP 实现**：顾客扫码点餐 + 商家接单/菜品/桌台/门店/统计；接口测试 47/47、界面全流程通过
- [x] 正式接口文档（`app/backend/docs/spec/api/`），两端可按契约开发
- [x] 顾客端技术选型 ADR（`web/docs/adr/0001~0003` 已接受，2026-11-01；渲染器 D5 待原型实测后定）
- [ ] 技术选型讨论（商家端 `app/docs/adr/0001`）
- [x] spec 功能文档与接口文档拆解（顾客端 web：基于 PRD v0.2，F-W001~F-W015 + 5 篇接口文档，草案待评审）
- [ ] spec 功能文档与接口文档拆解（商家端 app）
- [x] 搭建 Flutter 工程（顾客端 web：F-W001~F-W015 已实现，含 mock 模式与测试，2026-11-01）
- [ ] 搭建 Flutter 工程（商家端 app）
- [ ] M2：在线支付、WebSocket 推送、多门店、后厨打印

## 远程仓库

- Gitee：<https://gitee.com/xiaoheiyaya/somnia_-station>（origin）

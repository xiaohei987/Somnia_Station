# Somnia Station

餐饮**堂食扫码点餐系统** —— 顾客扫桌台二维码，在手机浏览器中自助点餐下单；商家通过 App 实时接单，并一站式管理菜品、桌台、门店与营业数据。

> **当前阶段：** 顾客端（web）已完成 M1 开发——spec 拆解完毕（草案待评审）、技术决策 ADR 已接受（`web/docs/adr/0001~0003`）、Flutter Web 工程搭建完成（mock 模式可全流程验收）；商家端（app）处于需求文档阶段，技术选型待讨论（`app/docs/adr/0001`）。

## 产品组成

| 端 | 目录 | 形态 | 框架 | 使用者 |
| --- | --- | --- | --- | --- |
| 顾客端 | `web/` | 移动端 Web（浏览器 / 微信内置浏览器） | Flutter（统一） | 到店顾客 |
| 商家端 | `app/` | 移动 App（Android 优先，iOS 随后） | Flutter（统一） | 门店店员、店长 |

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
│       │   ├── api/             # 接口文档
│       │   └── changes/         # 变更文档
│       └── adr/                 # 架构决策记录
└── app/                         # 商家端（Flutter App，暂无代码）
    └── docs/
        ├── spec/
        │   ├── features/
        │   ├── api/
        │   └── changes/
        └── adr/
```

## 文档体系与阅读顺序

1. **PRD**（`docs/prd/`）：产品需求总纲，先读总体 PRD，再读对应端 PRD；
2. **spec**（各端 `docs/spec/`）：PRD 评审通过后拆解——
   - `features/`：功能文档，把 FR-xx 拆成可开发、可验收的功能条目；
   - `api/`：正式接口文档（草案阶段见 `docs/prd/prd-api-draft.md`）；
   - `changes/`：变更文档，**任何** PRD/spec/ADR 的修改都必须在此登记；
3. **ADR**（各端 `docs/adr/`）：记录技术决策「为什么这样选」。顾客端 0001（技术栈选型）、0002（订单状态刷新机制）、0003（桌台会话与鉴权处理）已 **Accepted**（2026-11-01）；商家端 0001 仍为 Proposed 待讨论。

流程约定：PRD 定稿 → 拆解 spec（features + api）→ ADR 评审通过 → 搭建工程开发。开发期间的需求/设计变更：先改 PRD 或 spec，再登记到对应端的 `changes/`。

## 协作约定

- 主分支 `main`；功能分支 `feature/<端>-<简述>`；文档分支 `docs/<简述>`；
- 提交信息前缀：`docs:` / `feat(web):` / `feat(app):` / `fix:` / `chore:`；
- 修改 PRD 或 spec 的合并请求必须同步更新对应端 `changes/`；
- 文档语言：中文。

## 当前进展

- [x] 仓库初始化（结构 + 文档规范）
- [x] PRD 编写（总体 / 顾客端 / 商家端 / 接口草案；v0.2：多规格进 M1、打包自取进 M2）
- [x] 顾客端技术选型 ADR（`web/docs/adr/0001~0003` 已接受，2026-11-01；渲染器 D5 待原型实测后定）
- [ ] 技术选型讨论（商家端 `app/docs/adr/0001`；后端选型见总体 PRD Q5）
- [x] spec 功能文档与接口文档拆解（顾客端 web：基于 PRD v0.2，F-W001~F-W015 + 5 篇接口文档，草案待评审）
- [ ] spec 功能文档与接口文档拆解（商家端 app）
- [x] 搭建 Flutter 工程（顾客端 web：F-W001~F-W015 已实现，含 mock 模式与测试，2026-11-01）
- [ ] 搭建 Flutter 工程（商家端 app）
- [ ] 后端选型与搭建

## 远程仓库

- Gitee：<https://gitee.com/xiaoheiyaya/somnia_-station>（origin）

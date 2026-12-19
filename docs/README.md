# Somnia Station · 文档中心

> 全部产品与工程文档统一收纳于此。2026-11-06 起，顾客端（web）、商家端（app）、后端（backend）原先分置于各自代码目录下的三棵 docs 文档树已合并迁入本目录；**各端文档仍独立成篇、独立编号**，仅位置归并与索引统一。

## 阅读顺序

1. **PRD**（[prd/](prd/)）：产品需求总纲——先读[总体 PRD](prd/prd-overview.md)，再读对应端 PRD（[顾客端](prd/prd-web-client.md) / [商家端](prd/prd-merchant-app.md)）；[接口草案](prd/prd-api-draft.md)已被正式契约取代，仅作设计参考保留，正式契约见 `spec/api/`；
2. **spec · 功能规格**（[spec/features/](spec/features/)）：PRD 定稿后拆解为可开发、可验收的功能条目——顾客端 [features/web/](spec/features/web/)（F-W001~F-W015，已实现并验收）、商家端 [features/app/](spec/features/app/)（F-M001~F-M015，规格总览见 [overview.md](spec/features/app/overview.md)）；
3. **spec · 接口文档**（[spec/api/](spec/api/)：`backend-*.md` 为正式契约，与代码一致；`web-*.md` 为顾客端接口文档（已实现，2026-11-06 联调核销）；商家 App 集成约定见 [app-integration.md](spec/api/app-integration.md)）；
4. **ADR**（[adr/](adr/)：按端前缀 `web-` / `app-` / `backend-` 区分，编号按端独立递增）；
5. **spec · 变更登记**（[spec/changes/](spec/changes/)：**凡修改即登记**，顾客端 / 商家端 / 后端各一份日志）；
6. **test**（[test/](test/)）：自动化测试清单——覆盖点、运行方式、实跑记录与回归指引，见[测试文档索引](test/README.md)。人工检查写在发布 / 部署检查表和计划的「执行结果」里，不立用例文档。

## 目录导航

| 目录 / 文件 | 内容 | 主要状态 |
| --- | --- | --- |
| [prd/](prd/) | 总体 / 顾客端 / 商家端 PRD（已确认）、接口草案（已取代，仅作设计参考） | v0.2 已确认 |
| [spec/features/web/](spec/features/web/) | 顾客端功能规格 F-W001~F-W015 | 已实现（2026-11-10 验收核销） |
| [spec/features/app/](spec/features/app/) | 商家端功能规格 F-M001~F-M015 + [规格总览](spec/features/app/overview.md) | 已实现（2026-11-06 非真机验收完成；F-M010/012 真机验收暂缓；F-M015 真实 Gitee Release、真机覆盖升级、强制更新弹窗完成，模拟器补验 SHA-256 篡改/签名不一致/下载失败/检查失败；签名密钥轮换；取消安装/beta 设备侧经用户确认不再补测；不做多机型适配测试） |
| [spec/api/](spec/api/) | 正式接口文档 `backend-*`（与代码一致）、顾客端接口文档 `web-*`（已实现）、[商家 App 集成约定](spec/api/app-integration.md) | 正式版与代码一致 |
| [spec/integration/](spec/integration/) | 两端联调清单（扫码入口切换 Flutter Web）；新验收以 [store-data-consistency.md](spec/integration/store-data-consistency.md) 为准 | 已执行（2026-11-06），一致性规格 2026-11-07 复验通过 |
| [spec/changes/](spec/changes/) | 三端变更登记日志 | 持续更新 |
| [plan/](plan/) | 开发计划索引与历史计划归档（`001-简述.md` 顺序编号） | 持续更新 |
| [test/](test/) | 自动化测试清单、实跑记录与回归指引（`001-简述.md` 顺序编号；001～004 都是自动化测试文档——001、003 于 2026-12-19 原地改写为「原用例 → 脚本 / 巡检项」对照，人工用例、历史执行记录和一次性存档 005 已删除） | 持续更新 |
| [spec/data-model.md](spec/data-model.md) | 后端 SQLite 数据模型 | 与代码一致 |
| [adr/](adr/) | 三端架构决策记录（16 篇，按端前缀区分） | 见各篇状态 |
| [deploy-on-phone.md](deploy-on-phone.md) | 手机使用与部署指南 | — |
| [install-package.md](install-package.md) | 安装包、静默部署与商家 App 更新发布 | — |
| [screenshots/](screenshots/) | 界面 / APK / 模拟器验收截图 | — |

## 流程约定

- PRD 定稿 → 拆解 spec（features + api）→ ADR 评审通过 → 搭建工程开发；
- 开发期间的需求 / 设计变更：先改 PRD 或 spec，再登记到 [spec/changes/](spec/changes/) 对应端日志；
- 接口契约变更：先改正式接口文档（`spec/api/backend-*.md`），再同步依赖它的功能文档与变更登记；
- 开发计划统一登记在 [plan/](plan/)，执行完成后在 `spec/changes/` 登记结果并回填计划状态；
- 计划里的测试照常写在「验证方式」；自动化测试的清单和实跑记录在 [test/](test/)，人工检查的结论写在计划或发布 / 部署检查表里；计划 001–018 原有的测试内容已于 2026-12-19 从计划里删除（当时登记的测试文档 005 同日随 `docs/test/` 清理删除）；
- 金额一律整数分，时间一律 ISO 8601 UTC。

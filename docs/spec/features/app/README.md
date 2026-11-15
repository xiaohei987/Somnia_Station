# 商家端功能规格索引

> 桌台、菜单及测试门店的跨端一致性要求见[跨端联调规格](../../integration/store-data-consistency.md)；已实施并于 2026-11-07 完成自动化验收核销，真实到账保持人工验收。

按用户 2026-11-06 确认，本轮非真机验收以现有 Android 原生容器 + H5 工作台及后端为对象，不运行模拟器测试；真实设备及真实到账由用户后续自行验证。原规划的 Flutter 商家端尚未实现，本轮不以其作为验收对象。本轮各项证据及排除范围见[非真机验收记录](acceptance-non-device.md)。来源：[商家端 PRD](../../../../docs/prd/prd-merchant-app.md)及后续用户需求。全局约定见[规格总览](overview.md)。

| 编号 | 功能 | 上游 | 里程碑 | 文档 |
| --- | --- | --- | --- | --- |
| F-M001 | 登录、权限与网络 | US-M001、FR-M01/15/16 | M1 | [登录与基础能力](f-m001-session.md) |
| F-M002 | 新订单提醒 | US-M002、FR-M02 | M1 | [订单提醒](f-m002-notifications.md) |
| F-M003 | 订单查询和流转 | US-M003、FR-M03～06 | M1 | [订单管理](f-m003-orders.md) |
| F-M004 | 菜品、分类及规格 | US-M004、FR-M07～10/17 | M1 | [菜单管理](f-m004-menu.md) |
| F-M005 | 桌台及二维码 | US-M005、FR-M11/12 | M1 | [桌台管理](f-m005-tables.md) |
| F-M006 | 门店设置 | US-M006、FR-M13 | M1 | [门店设置](f-m006-store.md) |
| F-M007 | 营业统计 | US-M007、FR-M14 | M1 | [营业统计](f-m007-stats.md) |
| F-M008 | 自取订单与服务呼叫 | US-M003/008、FR-M18 | M2 | [M2 功能](f-m008-m2.md) |
| F-M009 | 现有商家 App 视觉与交互改版 | 商家工作台现状、ADR-0002 | 非真机验收完成 | [前端改版](f-m009-ui-redesign.md) |
| F-M010 | 桌台结算与 Vmq 收款试点 | 用户需求、后端 ADR-0002 | 非真机完成；真机暂缓 | [桌台结算](f-m010-table-checkout.md) |
| F-M011 | 统一商家账号与隔离测试工作台 | 用户需求、ADR-0003 | 非真机验收完成；设备复核暂缓 | [测试工作台](f-m011-tester-workbench.md) |
| F-M012 | 商家 App 内置收款通知监听 | 用户需求、ADR-0004 | 已接入，真实到账待验收 | [收款通知监听](f-m012-embedded-payment-listener.md) |
| F-M013 | 桌台码与菜单页接入顾客端 Web 页面 | US-M004/005、FR-M08/11/12、[ADR app-0005](../../../adr/app-0005-qr-menu-customer-web.md) | 已实现；非真机验收完成；真机复核沿用联调清单待办 | [跨端接入契约](f-m013-qr-menu-web-integration.md) |
| F-M014 | 桌台页结算入口与自动到账监听 | 用户需求、后端 ADR-0002、[ADR app-0006](../../../adr/app-0006-table-settlement-entry.md) | 非真机实施完成（2026-11-10）；真实到账验收沿用 F-M010/F-M012 暂缓口径 | [桌台页结算入口](f-m014-table-settlement-entry.md) |

修改规格时同步[登记变更](../../changes/app/README.md)；接口事实统一维护在[后端正式文档](../../api/README.md)。

# 商家端功能规格索引

除 F-M009（已实施于现有 Android WebView + H5 工作台）外，其余条目仍为草案，尚未表示商家 Flutter App 已实现；其中描述的功能已在现有 H5/后端参考实现中落地并有测试覆盖。来源：[商家端 PRD](../../../../docs/prd/prd-merchant-app.md)。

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
| F-M009 | 现有商家 App 视觉与交互改版 | 商家工作台现状、ADR-0002 | 待评审 | [前端改版](f-m009-ui-redesign.md) |

修改规格时同步[登记变更](../changes/README.md)；接口事实统一维护在[后端正式文档](../../../backend/docs/spec/api/README.md)。

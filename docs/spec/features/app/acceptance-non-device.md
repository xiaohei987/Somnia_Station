# 商家端非真机验收记录

日期：2026-11-06  
范围：按用户确认，以现有 Android 原生容器、H5 工作台和后端为验收对象；不运行模拟器或真机测试。原规划的 Flutter 商家端不属于本轮对象。所有业务流程使用隔离数据库、测试数据和合成收款码；真实设备、系统权限、实际支付通知、真实到账与现场网络由用户后续自行验证。

## 执行结果

| 功能 | 本轮非设备验证及证据 |
| --- | --- |
| F-M001 登录、权限与网络 | 正确及错误凭据、密码遮蔽、会话续期和撤销、离线退出、跨标签协调及切换账号时迟到响应：`test_merchant_sessions.py`、`test_merchant_browser.py`（Web Locks 和 IndexedDB 两种路径）、`test_merchant_data_errors_browser.py`、`test_tester_login.py`。店员账号在正常启动时停用（2026-11-07 起单角色口径：迁移用例自建遗留店员行验证停用与会话撤销）。 |
| F-M002 新订单提醒 | 真实后端加浏览器验证前台新增待接单、横幅、角标及勿扰；以浏览器替身观察声音/振动调用，并覆盖待支付、取消、零游标、多批事件、重复、快照失败、超过 100 单和前后台恢复：`test_merchant_notifications_browser.py`、`test_merchant_orders_recent.py`。真实设备的声音、振动和后台行为不在本轮范围。 |
| F-M003 订单管理 | `test_merchant_orders_browser.py`、`test_merchant_order_actions_browser.py`、`test_merchant_takeaway_browser.py` 覆盖筛选、分页、详情、拒单原因、完成确认、跨商家会话同步、冲突及结果未知；`ui_test.py` 在隔离本机测得接单和完成成功后顾客页面均在 10 秒内更新。 |
| F-M004 菜单与规格 | `test_merchant_menu_browser.py` 覆盖搜索、分类、价格校验、图片超限和失败恢复，以及三种状态到顾客接口的可见性和下单限制；变更 010 后新增行内删除按钮（强确认、顾客菜单断言）、多选模式（全选限当前筛选结果、切换筛选清空已选、点击行不进编辑表单）及批量删除/批量状态联动（部分成功跳过提示、空/超限 `4000`、失败刷新实际状态；删除与批量操作权限随 011 统一商家账号放宽为登录商家）；`test_customer_specs_browser.py` 和 `test_customer_takeaway.py` 覆盖两组规格、差价、编辑、下单与历史快照；顾客 Flutter widget 测试覆盖规格选择和明细显示。拍照及手机选图不在本轮范围。 |
| F-M005 桌台与二维码 | `test_merchant_tables_browser.py` 和 `smoke_test.py` 覆盖重名、编辑、停用、未完结提示、释放、二维码 PNG/SVG、下载失败、回环地址提示、旧码失效和新码有效；完成订单后仍需显式释放由冒烟流程验证。真实相册保存及扫码不在本轮范围。 |
| F-M006 门店设置 | `test_store_manual.py`、`test_merchant_stats_browser.py` 覆盖新旧数据迁移、门店上下线、顾客下单拦截、表单校验、失败保留输入；测试员设置与收款限制由 `test_tester_workbench_browser.py`、`test_tester_login.py` 覆盖。 |
| F-M007 营业统计 | `test_stats_caliber.py` 核对已收款、取消、跨日、菜品改名后的销量汇总及 TOP10；`test_merchant_stats_browser.py` 验证页面展示、日期、空数据、错误与重试。 |
| F-M008 自取与呼叫 | `test_takeaway_e2e_browser.py` 驱动顾客 Flutter Web 自取下单并检查商家 H5 同一取餐号和规格；`test_merchant_takeaway_browser.py` 检查堂食/自取卡片和详情；`test_customer_takeaway.py` 验证接口及桌台隔离；`test_merchant_service_calls_browser.py` 验证两个商家会话的提醒、处理同步和失败恢复。 |
| F-M009 界面与交互 | `test_merchant_ui_redesign.py` 验证浏览器断点、对比度、触控尺寸、导航、弹窗焦点及减少动态效果；`test_merchant_data_errors_browser.py` 和 `test_merchant_takeaway_browser.py` 覆盖店长/测试员错误恢复、输入保留、缩放限制移除和异步详情的语义及焦点。系统字体、实体屏幕阅读器与设备适配不在本轮范围。 |
| F-M010 桌台结算 | `test_checkout_api.py`、`test_checkout_domain.py`、`test_checkout_migration.py`、`test_checkout_browser.py`、`test_vmq_client.py`、`test_vmq_protocol.py` 验证快照、幂等、并发、异常、权限和旧模式；`test_payment_listener_vmq_integration.py` 以固定版本 Vmq 和合成数据联动 Somnia 回调及入账。真实扫码与到账不在本轮范围；同额误匹配试点风险仍需隔离账号和人工对账。 |
| F-M011 测试工作台 | `test_tester_login.py` 验证账号迁移、会话撤销、历史记录、跨门店隔离、事件/提醒及统计隔离、测试操作幂等与回滚；`test_tester_workbench_browser.py`、`test_tester_cache_upgrade.py` 和会话浏览器测试覆盖页面一致性、生成/重置、离线恢复、账号切换与缓存升级。 |
| F-M012 收款通知监听 | `test_payment_listener_api.py`、`test_payment_listener_inbox.py`、`test_payment_listener_browser.py` 验证身份、设备替换、心跳、去重、重启及不确定结果；`test_payment_listener_vmq_integration.py` 使用隔离 Vmq 验证合成事件、实际 Somnia 回调、订单和营收，重复上报不重复入账。Android 源码经临时签名 APK 构建校验，解析器 Java 检查通过；不代表真实微信/支付宝通知或真实到账。用户确认事件、核对及审计记录暂定长期保留、不自动删除。 |

## 回归记录

- 2026-11-06 复验：`python -m pytest tests` 排除独立服务脚本和 Android 设备/模拟器脚本，并提供本机固定版本 Vmq WAR（SHA-256 与本记录一致）：**119 项通过、0 失败**（含 `test_payment_listener_vmq_integration.py` 的 2 项 Vmq 集成）；不提供 WAR 时为 117 项通过、2 项跳过，另有 3 个子测试通过。
- 同日复验：`tests/smoke_test.py` 在隔离临时数据库上 49 项全部通过；`tests/ui_test.py` 在另一隔离数据库上完成顾客 Flutter Web 与商家工作台全流程并抓取控制台无报错；`web/` 顾客端 `flutter test` 75 项全部通过；Android 容器 6 个 Java 源文件以 android-34 平台 `javac` 编译通过（生成 R 桩，仅弃用提示）。
- Vmq 验收 WAR 的 SHA-256 为 `04039529217cb5af0960356ba0875d230ec4e6503df50cc0e3a4b2b89b244519`；其内容与本机干净检出的 `f0b0f29fac51a1b600dd8c2f215ee812cf8f5905` 源码目录下构建产物一致。Vmq 仅使用隔离 H2 内存库。
- `tests/smoke_test.py` 在独立临时数据库和本地服务上 49 项通过；`tests/ui_test.py` 在另一独立数据库上完成顾客 Flutter Web 与商家工作台的下单、接单、完成、二维码及统计联动，接单/完成到顾客展示均在断言的 10 秒内。
- 独立浏览器脚本：订单、近两天过滤、菜品、规格、桌台、统计、呼叫、界面、测试工作台、缓存升级和结算均通过；登录续期脚本的 Web Locks 和 IndexedDB 回退两种路径均通过。更新后的菜品三状态用例和测试门店提醒隔离用例单独复验通过。
- 顾客 Flutter 规格选择、详情、确认和订单状态 widget 测试 25 项通过。Android 容器使用临时密钥和占位 HTTPS 地址构建、签名及校验通过；不安装或连接设备。

此记录只确认上述非设备检查结果。代码中的前台轮询不能保证进程被杀后的实时提醒，Vmq 试点存在同额误匹配风险；真实通知格式、到账和设备能力均未通过本记录验收。

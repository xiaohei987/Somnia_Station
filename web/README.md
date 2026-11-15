# Somnia Station · 顾客端 Web（Flutter Web）

堂食扫码点餐顾客端：扫桌台二维码进入 `/t/{tableCode}`，浏览菜单、加购（含多规格）、下单并轮询订单状态。构建产物由后端同源托管（ADR-0004 D2），是唯一的扫码入口；旧 H5 顾客页已下线。

- 需求与验收标准：[docs/spec/features/web/](../docs/spec/features/web/)（F-W001 ~ F-W015）
- 接口契约：[docs/spec/api/](../docs/spec/api/)（顾客端草案为 `web-*` 前缀文档）
- 技术决策（Riverpod / go_router / dio / shared_preferences）：[docs/adr/](../docs/adr/)（`web-` 前缀）

## 运行

```bash
flutter pub get
flutter run -d chrome --dart-define=API_BASE_URL=http://127.0.0.1:8000   # 连接本机后端
```

> API 地址策略（ADR-0004 D4）：`API_BASE_URL` 为空时**同源直连**（托管构建零配置）；
> 本地 `flutter run` 的开发服务器端口 ≠ 后端端口，必须显式传后端地址。

本地一键启动（自动起后端 + flutter run，Chrome 优先）：

```bat
web\start_web.bat          # 双击或命令行；参数 edge / windows 可选设备
```

## mock 演示模式（显式开启）

```bash
flutter run -d chrome --dart-define=API_MOCK=true
```

mock 模式演示入口（打开根路径 `/` 可见）：

| 桌台码 | 场景 |
| --- | --- |
| `t-a1b2c3` | 正常桌台（3号桌，多规格菜品） |
| `t-closed` | 门店未营业（可浏览，下单拦截 1002） |
| `t-stopped` | 桌台已停用（1003） |
| `badcode` | 无效桌台码（404x 错误页） |
| `t-expired` | 首次会话失效（验证 401x 自动重建重放，ADR-0003） |

mock 订单状态推进：下单后约 8s → 制作中、20s → 已完成；备注含「测试拒单」→ 6s 后取消并返回拒单原因。

## 构建与部署（后端同源托管）

```bash
flutter analyze && flutter test && flutter build web
python app/backend/scripts/sync_flutter_web.py
```

同步脚本把 `web/build/web` 镜像到 `app/backend/static/flutter/`（跳过
`flutter_service_worker.js`，顾客端暂不启用 SW，ADR-0004 D6），产物不入库。
后端将 `/t/{tableCode}`（含子路径 SPA fallback）与根级资产
（`main.dart.js` / `flutter_bootstrap.js` / `assets/` / `canvaskit/` / `images/`）
指向该目录；构建缺失时 `/t/*` 返回引导页。

## 特性开关与配置（--dart-define）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `API_BASE_URL` | 空（同源直连） | 后端地址；托管构建无需配置 |
| `API_MOCK` | false | `true` 启用内置 mock 演示模式（不访问真实后端） |
| `POLL_INTERVAL_MS` | 5000 | 订单轮询间隔，自动收敛到 5–10s（ADR-0002） |
| `FLAG_TAKEAWAY` | true | F-W015 打包自取（M2）；M1 发布置 false |
| `FLAG_CALL_SERVICE` | true | F-W013 呼叫服务（M2）；M1 发布置 false |

## 质量检查

```bash
flutter analyze   # 0 issue
flutter test      # 单元 + widget 测试
flutter build web # 生产构建
```

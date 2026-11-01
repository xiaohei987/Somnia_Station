# Somnia Station · 顾客端 Web（Flutter Web）

堂食扫码点餐顾客端：扫桌台二维码进入 `/t/{tableCode}`，浏览菜单、加购（含多规格）、下单并轮询订单状态。

- 需求与验收标准：[web/docs/spec/features/](docs/spec/features/)（F-W001 ~ F-W015）
- 接口契约：[web/docs/spec/api/](docs/spec/api/)
- 技术决策（Riverpod / go_router / dio / shared_preferences）：[web/docs/adr/](docs/adr/)

## 运行

```bash
flutter pub get
flutter run -d chrome          # mock 模式（未配置 API_BASE_URL 时启用内置模拟接口）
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

## 连接真实后端

```bash
flutter run -d chrome --dart-define=API_BASE_URL=https://api.example.com
```

## 特性开关与配置（--dart-define）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `API_BASE_URL` | 空（mock） | 后端地址；仅 HTTPS |
| `POLL_INTERVAL_MS` | 5000 | 订单轮询间隔，自动收敛到 5–10s（ADR-0002） |
| `FLAG_TAKEAWAY` | true | F-W015 打包自取（M2）；M1 发布置 false |
| `FLAG_CALL_SERVICE` | true | F-W013 呼叫服务（M2）；M1 发布置 false |

## 质量检查

```bash
flutter analyze   # 0 issue
flutter test      # 单元 + widget 测试
flutter build web # 生产构建
```

# Somnia Station · 后端（app/backend/）

堂食扫码点餐系统的服务端。**已完成 MVP 并跑通两端全流程**：顾客扫码点餐 → 商家接单出餐 → 统计沉淀。

- 技术栈与决策记录：[`docs/adr/backend-0001-backend-tech-stack.md`](../../docs/adr/backend-0001-backend-tech-stack.md)
- 正式接口文档：[`docs/spec/api/README.md`](../../docs/spec/api/README.md)
- 数据模型：[`docs/spec/data-model.md`](../../docs/spec/data-model.md)
- **手机使用与部署指南：[`docs/deploy-on-phone.md`](../../docs/deploy-on-phone.md)**

```
顾客手机浏览器  ──┐                        ┌── 商家手机（/m/ 工作台）
  扫码 /t/<桌台码> │  ┌──────────────────┐  │   或后续 Flutter App
                  ├─▶│  FastAPI 单进程   │◀─┤   接单 / 菜品 / 桌台 / 统计
  顾客端 Flutter Web│  │  /api/v1 + 静态托管│  │
                  └─▶│  SQLite (WAL)    │◀─┘
                     └──────────────────┘
```

## 1. 三条命令跑起来

```bash
cd app/backend
pip install -r requirements.txt          # fastapi / uvicorn / segno
python run.py                            # 默认 0.0.0.0:8000，自动建库 + 写演示数据
```

### 不想装 Python？用安装包（推荐给门店）

`app/backend/release/` 里是两个打包好的产物，目标电脑**零依赖**：

| 文件 | 用途 |
| --- | --- |
| `SomniaStation-Setup-0.1.0.exe` | Windows 安装包：桌面图标、开机自启、防火墙放行、可卸载，约 19 MB |
| `SomniaStation-portable-0.1.0.zip` | 绿色版：解压双击 `启动点餐系统.bat` 即用，约 10 MB |
| `SomniaStation-1.0.0.apk` | 手机安装包（商家）：Android 5.0+，装完自动发现门店电脑，≈41 KB |

安装/部署细节（静默参数、目录结构、备份、升级、SmartScreen 提示）见 [`docs/install-package.md`](../../docs/install-package.md)。
重新打包：`python packaging/build.py`（需要 `pip install pyinstaller pillow`）。

启动后终端会打印本机与局域网地址。打开：

| 入口 | 地址 | 说明 |
| --- | --- | --- |
| 顾客点餐页 | `http://<电脑IP>:8000/t/t-a1b2c3` | 二维码指向这里 |
| 商家工作台 | `http://<电脑IP>:8000/m/` | 手机/电脑都能用 |
| 接口文档（Swagger） | `http://<电脑IP>:8000/api/docs` | 可直接试调 |

演示账号：统一商家账号 `manager / manager123`（统一商家账号方案，见 ADR-0003 / F-M011）；演示桌台码：`t-a1b2c3`、`t-d4e5f6` …

测试员账号：`test / test123?`（英文问号），登录后进入独立测试门店；测试门店禁止真实收款。服务启动时为新旧数据库初始化，重复启动不重置；若用户名或测试门店 ID 已占用则不覆盖，需查看服务日志处理冲突。更新代码后须重启后端；已有安装包需重新打包部署。

## 2. 手机上怎么用（关键一步）

1. 手机和这台电脑（或门店主机）**连同一个 Wi-Fi**；
2. 用手机浏览器打开终端里打印的 `http://<电脑IP>:8000/m/`（打不开就是防火墙/网段问题，见 [部署指南](../../docs/deploy-on-phone.md)）；
3. 登录商家工作台，在「桌台」页查看或下载二维码；顾客扫码进入点餐页 → 选菜 → 提交；
4. 另一台手机（或同一台手机切标签页）打开 `http://<电脑IP>:8000/m/` 用 `manager/manager123` 登录 → 顶部「待处理」角标 + 铃声提醒 → 接单 → 出餐完成；
5. 顾客端订单状态页每 5 秒轮询（ADR-0002），会自动变成「商家正在制作 → 订单已完成」。

> 二维码地址优先使用 `SOMNIA_PUBLIC_BASE_URL`，否则由访问时的 Host 决定。用 `127.0.0.1` 打开商家工作台时，手机无法访问该地址；请用手机可访问的局域网地址打开，或配置公开地址。

### 手机把工作台装到桌面（PWA，不走应用商店）

`/m/` 是标准 PWA（`manifest` + Service Worker + 图标），装完有独立图标、全屏无地址栏、断网也能打开页面壳：

- **Android**：访问 `/download/SomniaStation.apk` 下载安装包，或打开 `/m/` 后点「📲 安装到桌面」；
- **iOS Safari**：分享 →「添加到主屏幕」；
- 微信内置浏览器不支持直接安装：先「在浏览器打开」再装。

接口请求不经过 Service Worker 缓存（`/api/*` 直连），所以离线只是页面壳可用，订单数据永远取最新。


## 3. 技术栈（对应总体 PRD Q5）

| 层 | 选择 | 理由 |
| --- | --- | --- |
| 语言/框架 | Python 3.8+ / FastAPI 0.124 | 契约即文档（自动 OpenAPI），团队可读性高，门店单机可跑 |
| 服务 | uvicorn（单进程，多线程） | 单店规模无需反向代理；一台电脑起来就能营业 |
| 数据库 | SQLite（WAL，写操作串行锁） | 零运维、单文件、易备份；30 桌并发量级足够 |
| 鉴权 | 商家：HS256 token（标准库实现）；顾客：桌台匿名会话 token 存库 | 不引第三方库；顾客端无需注册登录（PRD 非目标） |
| 图片 | 服务端接收原图落本地 `data/uploads`，静态托管 | 免对象存储账号；后续可切 OSS，接口不变 |
| 二维码 | segno 出矩阵 + 自绘 SVG/PNG（纯 zlib） | 不依赖 Pillow，手机长按即可存相册 |
| 实时性 | M1 事件轮询（5s）+ SSE 预留 | 与商家端 ADR D5「v1 轮询」一致，M2 换 WebSocket 不改契约 |

## 4. 目录结构

```
app/backend/
├── run.py                  # 启动脚本（打印手机访问地址）
├── requirements.txt
├── somnia/
│   ├── main.py             # 应用装配、错误处理、静态托管
│   ├── config.py           # 环境变量配置（端口/时区/会话时长/上传上限）
│   ├── db.py               # SQLite 连接、schema、写事务锁
│   ├── domain.py           # 领域逻辑：下单、状态机、事件、统计口径
│   ├── security.py         # 密码哈希、商家 token、桌台会话
│   ├── serializers.py      # 行 → DTO（camelCase，与接口草案一致）
│   ├── schemas.py          # 请求体校验（pydantic）
│   ├── qr.py               # 二维码 SVG/PNG 渲染
│   ├── seed.py             # 演示门店数据（幂等）
│   └── routers/            # auth / menu / orders / merchant_* / service_calls / uploads
├── static/
│   ├── flutter/            # 顾客端 Flutter Web 构建产物（scripts/sync_flutter_web.py 同步，不入库）
│   └── merchant/           # 商家工作台 H5（手机优先，App 的验收参照）
├── scripts/
│   └── sync_flutter_web.py # web/build/web → static/flutter（跳过 flutter_service_worker.js）
├── tests/
│   ├── smoke_test.py       # 接口级端到端断言（需服务已启动）
│   ├── test_*.py           # pytest 单测/接口/浏览器测试（python -m pytest tests）
│   └── ui_test.py          # 无头 Chromium 跑通两端界面流程 + 抓控制台报错
```

> **部署前必须先构建顾客端**（ADR-0004）：`cd web && flutter build web` → `python app/backend/scripts/sync_flutter_web.py`。构建缺失时 `/t/*` 返回引导页而非点餐页。

## 5. 已实现能力（对照 PRD）

| PRD | 能力 | 状态 |
| --- | --- | --- |
| FR-W01/02/03 | 桌台码识别、分类菜单、售罄置灰 | ✅ |
| FR-W04 | 菜品关键词搜索（菜单页 + `GET /menu?q=`） | ✅ |
| FR-W05 | 菜品详情弹层 | ✅ |
| FR-W06 | 购物车增减/清空、整数分计算 | ✅ |
| FR-W07/08 | 确认页（人数/备注）、下单、失败提示 | ✅ |
| FR-W09 | 订单状态轮询（4s）、拒单原因展示 | ✅ |
| FR-W10 | 加菜（同桌新订单） | ✅ |
| FR-W11 | 线下收款口径（`paymentMode=offline`，下单即待接单） | ✅ |
| FR-W12 | 统一错误码 + 重试、`clientOrderNo` 幂等防重复下单 | ✅ |
| FR-W13 | 呼叫服务 + 60s 冷却（P1 已提前实现） | ✅ |
| FR-M01 | 账号密码登录、登录态、退出 | ✅ |
| FR-M02 | 新单提醒：轮询 + 铃声/震动/角标（App 端渲染） | ✅ |
| FR-M03/04/05/06 | 列表分状态、详情、接单/拒单/完成、状态同步 | ✅ |
| FR-M07/08/09/10 | 菜品列表/搜索/上下架售罄/新增编辑/图片上传/分类管理 | ✅ |
| FR-M11/12 | 桌台增删改、状态、二维码生成/重新生成/下载 | ✅ |
| FR-M13 | 门店名/公告/营业时间/默认人数/支付模式 | ✅ |
| FR-M14 | 今日概览、菜品 TOP、日期范围营收趋势 | ✅ |
| FR-M15 | 统一商家账号：单一商家角色全权限，店员角色停用迁移（ADR-0003） | ✅ |
| FR-M16 | 统一错误提示与重试 | ✅ |

## 6. 测试

```bash
python -m pytest tests --ignore=tests/smoke_test.py --ignore=tests/ui_test.py   # 单测/接口/浏览器测试
python tests/smoke_test.py            # 需要服务已启动
python tests/ui_test.py               # 需要 playwright + chromium，产出仓库根 docs/screenshots/
```

当前状态：pytest 全量通过（含顾客端 Flutter Web 托管、烧烤演示数据集）；smoke / 界面（顾客 Flutter semantics DOM 全流程 + 商家接单全流程 + 接单/完成联动）通过且无控制台报错。

## 7. 已拍板的口径（与 PRD 开放问题对应）

| 编号 | 结论 | 落地位置 |
| --- | --- | --- |
| Q1 支付 | MVP 线下收款：`paymentMode=offline` 下单直接 `pending_accept`，接单即视为确认收款（`paidAt` 落库）；M2 切 `online` 后恢复 `pending_pay` 分支，模拟支付接口 `/orders/{id}/pay` 仅联调用 | `domain.create_order` / `transition_order` |
| Q3 加菜 | 独立订单，挂同一桌台 | `POST /orders`（同会话多次下单） |
| Q4 提醒 | v1 事件轮询（`/merchant/orders/events?since=`），SSE `/merchant/stream` 预留 | `routers/merchant_orders.py` |
| Q5 后端 | 本目录（FastAPI + SQLite 单机） | 见 ADR-0001 |
| Q7 多门店 | 表内已带 `store_id`，v1 只用一条门店记录 | `db.py` schema |

## 8. 已知边界（M2 待做）

- 在线支付（微信 JSAPI/H5）与退款对账；
- WebSocket 实时推送替代轮询、厂商推送通道；
- 菜品图片走对象存储 + CDN；多门店/多员工管理界面；
- 后厨分单打印（Q6）、会员与营销；
- HTTPS 证书与反向代理（门店内网可先 HTTP，公网必须 HTTPS）。

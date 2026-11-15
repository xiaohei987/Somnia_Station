# 门店 / 桌台 / 菜品 / 上传 / 呼叫服务

上游：商家端 US-M004~M006 / FR-M07~M13、FR-M15；接口草案 §3.2 / §3.3 / §3.6。

权限约定：统一商家账号（ADR-0003），登录商家即可读写本店资源；跨门店资源一律 `4040`，与角色无关的越权场景（测试工具、测试门店收款）仍返回 `4030`。

## 门店设置

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| GET | `/merchant/store` | 商家 |
| PUT | `/merchant/store` | **商家** |

`GET` 响应 `data`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id / name / announcement | string | 门店名、公告（顾客端顶部展示） |
| openTime / closeTime | string | 旧客户端兼容字段，仍可读写 `HH:MM`，不影响营业状态 |
| open | boolean | 持久化的手动营业状态 |
| themeColor | string | 顾客端主题色 |
| defaultDiners | number | 顾客端默认就餐人数 |
| paymentMode | string | `offline`（线下收款）/ `online`（模拟在线支付）/ `vmq`（桌台结算试点） |
| phone / address | string | 门店联系方式 |
| updatedAt | string | ISO8601 UTC |

`PUT` 请求：上述字段任意子集（`openTime/closeTime` 需 `HH:MM`，`paymentMode` 需枚举值）；返回更新后的门店对象。支付模式由系统维护，普通门店设置只能保留当前模式；启用 `vmq` 通过[收款码保存接口](backend-checkout.md)完成同步验证。`open` 为布尔值，修改后顾客端下次刷新门店信息生效。旧客户端只提交时间不会更改状态；旧客户端无法控制上下线，需更新客户端。升级旧库时按升级时刻及原营业时间计算一次初始状态；新门店默认上线。

## 桌台

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/merchant/tables?status=free\|dining` | 商家 | 列表（含 `openOrderCount`、`currentDiners`） |
| POST | `/merchant/tables` | **商家** | 新增，`{ name, seats?, sort? }` |
| PUT | `/merchant/tables/{id}` | **商家** | 改名/改座/启用停用/手动置状态 |
| DELETE | `/merchant/tables/{id}` | **商家** | 删除桌台（物理删除）→ `{ "deleted": id }`；桌台会话随删，旧码扫码返回 `4041` |
| POST | `/merchant/tables/{id}/release` | 商家 | 结账离店 → 置回 `free`；同时清空本桌本轮经营（2026-11-12）：未收款的进行中堂食订单（pending_pay/pending_accept/cooking，被活跃结算快照锁定的除外）自动取消，全部订单写入 `customer_cleared_at`（顾客订单页清空不留记录，商家端记录保留）→ 返回桌台对象并附 `releaseCleanup: { cancelled, cleared }` |

`currentDiners` 是最近一次堂食订单提交的人数；加单时更新，释放或停用桌台时清空。空闲桌台和没有记录的旧桌台返回 `null`；打包订单不影响人数。

桌台对象：

```json
{ "id": "tb0a1b2c3", "name": "3号桌", "status": "dining", "seats": 4, "currentDiners": 3, "enabled": true, "sort": 1, "tableCode": "t-a1b2c3", "openOrderCount": 2 }
```

- 桌号在同门店内唯一（重复 `1004`）；`tableCode` 允许自定义，不传则自动生成；
- `status` 由系统维护：顾客下单自动转 `dining`；离开时由商家「释放」或结账流程置 `free`（出餐完成**不**自动释放）；
- **删除与停用**：DELETE 为物理删除——`table_sessions` 随桌清理，桌台码释放可复用，旧码扫码返回 `4041`；删除前把桌名快照写入该桌的历史订单/服务呼叫记录（`orders.table_name` / `service_calls.table_name`），序列化时桌台行存在用实时桌名、已删除回退快照，历史展示不受影响。`PUT { enabled: false }` 停用仍可逆（顾客端返回 `1003`）。

## 桌台二维码

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/merchant/tables/{id}/qrcode` | **商家** | 返回二维码内容 + 可直接内联渲染的 SVG |
| GET | `/merchant/tables/{id}/qrcode.png` | 商家（可 `?token=`） | PNG，`scale=4..40` |
| GET | `/merchant/tables/{id}/qrcode.svg` | 商家（可 `?token=`） | SVG |
| POST | `/merchant/tables/{id}/qrcode/regenerate` | **商家** | 换新 `tableCode`，旧二维码立即失效 |

`GET /qrcode` 响应 `data`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| tableCode / tableName | string | 桌台码与桌名 |
| url | string | 二维码内容，形如 `http://192.168.1.10:8000/t/t-a1b2c3` |
| svg | string | 完整 `<svg>` 字符串（前端直接 innerHTML） |
| pngUrl / svgUrl | string | 图片下载地址 |
| baseUsed | string | 本次二维码里实际使用的地址前缀 |

**地址前缀可覆盖**：三个 GET 都支持 `?base=http://192.168.1.10:8000`。手机能访问哪个地址就写哪个（换 Wi-Fi、换电脑、上公网都要重新生成），这是「扫码打不开」最常见的原因。

## 菜品

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/merchant/dishes?categoryId=&keyword=&status=` | 商家 | 全量（含已下架） |
| POST | `/merchant/dishes` | 商家 | 新增：`{ name, price, categoryId, image?, description?, status?, sort? }` |
| PUT | `/merchant/dishes/{id}` | 商家 | 改任意字段（`price` 单位分） |
| PATCH | `/merchant/dishes/{id}/status` | 商家 | `{ "status": "on" \| "off" \| "soldout" }` |
| DELETE | `/merchant/dishes/{id}` | **商家** | 物理删除（历史订单明细已快照菜名/价格，不受影响） |
| POST | `/merchant/dishes/batch-delete` | **商家** | 批量删除：`{ "ids": ["d1", …] }`（1～100 条，服务端去重）→ `{ "deleted": ["d1"], "missing": ["d2"] }`，物理删除，历史订单快照不受影响 |
| PATCH | `/merchant/dishes/batch-status` | 商家 | 批量改状态：`{ "ids": ["d1"], "status": "on" \| "off" \| "soldout" }`（1～100 条，服务端去重）→ `{ "updated": 1, "missing": ["d2"] }` |

批量接口约定（[变更 010](../../changes/app/010-菜品列表删除按钮与多选批量操作.md)）：

- `ids` 为空、超过 100 条或 `status` 非法按参数错误返回（`4000`）；部分成功不视为失败；
- 不属于本门店的 id 一律计入 `missing`，不区分不存在与无权（防探测）；批量删除同样硬删除，顾客购物车中已删菜品行由菜单同步按售罄处理，提交时按「菜品不存在或已删除」拦截；
- 前端配套：菜品工具栏「多选」进入多选模式（全选仅作用于当前筛选结果、切换筛选清空已选），登录商家均可使用行内删除与批量删除（统一商家账号，ADR-0003）。

菜品状态语义：

| status | 顾客端可见 | 可下单 | 场景 |
| --- | --- | --- | --- |
| `on` | ✅ | ✅ | 正常售卖 |
| `soldout` | ✅（置灰标「售罄」） | ❌ `1001` | 临时卖完，今天还要卖 |
| `off` | ❌ | ❌ `1001` | 下架/停售 |

## 分类

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/merchant/categories` | 商家 | 含 `dishCount` |
| POST | `/merchant/categories` | **商家** | `{ name, sort? }` |
| PUT | `/merchant/categories/{id}` | **商家** | 改名/排序/启用 |
| DELETE | `/merchant/categories/{id}` | **商家** | 删除，其下菜品自动转 `off`，避免顾客端出现「无主菜品」 |

## 图片上传

| 方法 | POST | 路径 | /api/v1/merchant/uploads | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

- **原始二进制直传**（不用 multipart，免额外依赖）：`Content-Type: image/jpeg|png|webp|gif`，`?filename=` 可选；
- 上限 5MB（`SOMNIA_UPLOAD_MAX`）；响应 `{ url, path, size, originalName }`；
- `url` 是带 Host 的绝对地址（按上传时的访问地址生成）；调用方应保存 `path`（相对路径 `/uploads/…`）写入 `dishes.image`，保证顾客端任意部署地址同源可达（跨端契约见 F-M013 / ADR app-0005）；历史已存的绝对 URL 按原值展示，部署需保证其主机可达；
- Flutter 侧等价实现：`dio.post('/merchant/uploads', data: file.openRead(), options: Options(headers: {'Content-Type': 'image/jpeg'}))`。

示例：
```bash
curl -X POST "http://HOST:8000/api/v1/merchant/uploads?filename=fish.jpg" \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: image/jpeg" --data-binary @fish.jpg
```

## 呼叫服务（P1 / 已实现）

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| POST | `/service-calls` | 顾客 | `{ kind: "service" \| "bill" \| "water", note? }`，60s 冷却（`1007`） |
| GET | `/merchant/service-calls?status=pending` | 商家 | 近 100 条 |
| POST | `/merchant/service-calls/{id}/resolve` | 商家 | 标记普通呼叫已处理；须经桌台结算的结账呼叫只能由结算成功自动处理 |

呼叫对象的 `checkoutRequired` 表示应进入桌台结算；该归属在创建时保留，模式切换不能绕过结算。结算接口详见 [checkout.md](backend-checkout.md)。

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-07 | 实施[变更 012](../../changes/app/012-桌台物理删除.md)：`DELETE /merchant/tables/{id}` 语义由「停用（软删除）」改为「物理删除」——真删桌台行并随删 `table_sessions`（旧码返回 `4041`），删除前把桌名快照写入历史订单/服务呼叫（`table_name` 列）保证历史展示；配套商家 H5 桌台卡片与编辑弹窗删除按钮。同日修订：按产品决定取消「有记录拒绝删除（1009）」限制，改为无条件物理删除 + 快照 | xiaohei987（需求），ZCode 实施 |
| 2026-11-07 | 实施[变更 011](../../changes/app/011-移除店员角色统一商家权限.md)：本文件所有接口鉴权统一为登录商家（原「店长」列与删除/批量删除的角色限制随统一商家账号角色边界移除；010 的 batch-delete 由 `require_manager` 改为商家鉴权） | xiaohei987（需求），ZCode 实施 |
| 2026-11-07 | 实施[变更 010](../../changes/app/010-菜品列表删除按钮与多选批量操作.md)：菜品新增 `POST /merchant/dishes/batch-delete`（店长）与 `PATCH /merchant/dishes/batch-status`（商家）两个批量端点，1～100 条去重、越权 id 统一计 `missing` 防探测、部分成功不算失败；配套商家 H5 行内删除按钮、多选模式与批量工具栏 | 行内删除入口缺失、打烊清理菜单与批量下架需逐个操作 | xiaohei987（需求），ZCode 实施 |
| 2026-11-06 | 上传接口使用约定更新：调用方保存 `path`（相对路径）写入 `dishes.image`，替代原「直接写入绝对 `url`」指引；响应契约不变（`url` + `path` 均保留）。依据 F-M013 / [ADR app-0005](../../adr/app-0005-qr-menu-customer-web.md) | xiaohei987（决策），ZCode 整理 |
| 2026-11-01 | 初版：落地草案 §3.2 / §3.3 / §3.6；二维码增加 `base` 覆盖与 PNG/SVG 直出；上传改为原始 body | — |

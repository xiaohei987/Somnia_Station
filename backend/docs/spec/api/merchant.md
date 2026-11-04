# 门店 / 桌台 / 菜品 / 上传 / 呼叫服务

上游：商家端 US-M004~M006 / FR-M07~M13、FR-M15；接口草案 §3.2 / §3.3 / §3.6。

权限约定：**读**接口店员即可；**写门店设置、桌台、分类、二维码**限店长（`4030`）；**菜品写**（含上下架/售罄）店员可做——高峰时店员必须先能一键售罄。

## 门店设置

| 方法 | 路径 | 鉴权 |
| --- | --- | --- |
| GET | `/merchant/store` | 商家 |
| PUT | `/merchant/store` | **店长** |

`GET` 响应 `data`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id / name / announcement | string | 门店名、公告（顾客端顶部展示） |
| openTime / closeTime | string | `HH:MM`（24 小时制，支持跨零点如 `17:00`–`02:00`） |
| open | boolean | 当前是否营业中（服务端按门店时区实时计算） |
| themeColor | string | 顾客端主题色 |
| defaultDiners | number | 顾客端默认就餐人数 |
| paymentMode | string | `offline`（线下收款）/ `online`（在线支付，M2） |
| phone / address | string | 门店联系方式 |
| updatedAt | string | ISO8601 UTC |

`PUT` 请求：上述字段任意子集（`openTime/closeTime` 需 `HH:MM`，`paymentMode` 需枚举值）；返回更新后的门店对象。改完顾客端**下一次请求即生效**（无缓存）。

## 桌台

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/merchant/tables?status=free\|dining` | 商家 | 列表（含 `openOrderCount`） |
| POST | `/merchant/tables` | **店长** | 新增，`{ name, seats?, sort? }` |
| PUT | `/merchant/tables/{id}` | **店长** | 改名/改座/启用停用/手动置状态 |
| DELETE | `/merchant/tables/{id}` | **店长** | 停用（软删除，`enabled=0`） |
| POST | `/merchant/tables/{id}/release` | 商家 | 结账离店 → 置回 `free` |

桌台对象：

```json
{ "id": "tb0a1b2c3", "name": "3号桌", "status": "dining", "seats": 4, "enabled": true, "sort": 1, "tableCode": "t-a1b2c3", "openOrderCount": 2 }
```

- 桌号在同门店内唯一（重复 `1004`）；`tableCode` 允许自定义，不传则自动生成；
- `status` 由系统维护：顾客下单自动转 `dining`；离开时由商家「释放」或结账流程置 `free`（出餐完成**不**自动释放）。

## 桌台二维码

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/merchant/tables/{id}/qrcode` | **店长** | 返回二维码内容 + 可直接内联渲染的 SVG |
| GET | `/merchant/tables/{id}/qrcode.png` | 商家（可 `?token=`） | PNG，`scale=4..40` |
| GET | `/merchant/tables/{id}/qrcode.svg` | 商家（可 `?token=`） | SVG |
| POST | `/merchant/tables/{id}/qrcode/regenerate` | **店长** | 换新 `tableCode`，旧二维码立即失效 |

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
| DELETE | `/merchant/dishes/{id}` | **店长** | 物理删除（历史订单明细已快照菜名/价格，不受影响） |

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
| POST | `/merchant/categories` | **店长** | `{ name, sort? }` |
| PUT | `/merchant/categories/{id}` | **店长** | 改名/排序/启用 |
| DELETE | `/merchant/categories/{id}` | **店长** | 删除，其下菜品自动转 `off`，避免顾客端出现「无主菜品」 |

## 图片上传

| 方法 | POST | 路径 | /api/v1/merchant/uploads | 鉴权 | 商家 | 状态 | 已实现 |
| --- | --- | --- | --- | --- | --- | --- | --- |

- **原始二进制直传**（不用 multipart，免额外依赖）：`Content-Type: image/jpeg|png|webp|gif`，`?filename=` 可选；
- 上限 5MB（`SOMNIA_UPLOAD_MAX`）；响应 `{ url, path, size, originalName }`；
- `url` 是带 Host 的绝对地址，直接写入 `dishes.image` 即可；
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
| POST | `/merchant/service-calls/{id}/resolve` | 商家 | 标记已处理 |

### 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-11-01 | 初版：落地草案 §3.2 / §3.3 / §3.6；二维码增加 `base` 覆盖与 PNG/SVG 直出；上传改为原始 body | — |

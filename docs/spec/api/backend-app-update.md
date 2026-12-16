# 商家 App 更新接口（F-M015）

公开只读接口，供商家 Android App 在冷启动、24 小时节流检查和设置页手动检查时读取最新版本。App 固定请求**官方更新服务**（当前 `https://123.207.16.185`），不跟随门店当前连接的服务器；接口不需要登录，不返回任何密钥或带签名的下载地址。

| 方法 | 路径（`/api/v1` 下） | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/app/update?channel=stable\|beta` | — | `stable` 返回正式 Release，`beta` 返回测试 Release；缺省 `stable`。 |

## 响应

成功（`200`）：

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "channel": "stable",
    "versionCode": 7,
    "versionName": "1.3.0",
    "minVersionCode": 6,
    "apkUrl": "https://gitee.com/xiaoheiyaya/somnia_-station/releases/download/v1.3.0/SomniaStation-1.3.0.apk",
    "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    "size": 56000,
    "notes": "修复……；新增……",
    "publishedAt": "2026-12-11T12:00:00+08:00"
  }
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `channel` | string | `stable` / `beta`，与请求渠道一致。 |
| `versionCode` | int | 严格递增的正整数；App 用它判断是否更新。 |
| `versionName` | string | 语义化版本，如 `1.3.0`、`1.3.1-beta.1`。 |
| `minVersionCode` | int | 最低可继续使用的版本；App 当前 `versionCode` 低于它时强制更新。`minVersionCode <= versionCode`。 |
| `apkUrl` | string | 仅 `https://gitee.com/<owner>/<repo>/releases/download/...` 的 APK 直链，不含查询参数。 |
| `sha256` | string | APK 全文件 SHA-256，64 位小写十六进制。 |
| `size` | int | APK 字节数，必须与实际文件一致。 |
| `notes` | string | 纯文本更新说明，最长 2000 字；App 不按 HTML 渲染。 |
| `publishedAt` | string | 发布时间，ISO 8601；可为空字符串。 |

## 错误行为

| code | HTTP | 场景 |
| --- | --- | --- |
| 4000 | 400 | `channel` 不是 `stable` / `beta`。 |
| 4040 | 404 | 该渠道没有可用 Release，或更新服务被关闭（`SOMNIA_APP_UPDATE_ENABLED=0`）。App 视为“没有更新”，不弹窗。 |
| 5020 | 503 | 无缓存且 Gitee 不可达、超时或返回不符合契约。App 视为“检查失败”，不弹更新窗，可提示重试。 |

## 数据来源与校验

后端读取 Gitee 公开仓库 `GET /api/v5/repos/{owner}/{repo}/releases?per_page=20`：

1. `stable` 过滤 `prerelease=false`，`beta` 过滤 `prerelease=true`，再按 `created_at` 取最新；Gitee 列表不保证最新在前，不能只取数组第一个。不使用 `releases/latest`。列表中的源码 zip/tar 自动忽略。
2. 读取该 Release 中名为 `update.json` 的资产，并要求 `SomniaStation-{versionName}.apk` 资产同时存在。
3. 逐项校验必填字段、类型、长度、`sha256` 格式、`size > 0`、`minVersionCode <= versionCode`、`channel` 与 `prerelease` 一致、`apkUrl` 为 HTTPS 的 Gitee Release 下载地址且文件名与 APK 资产一致；`Release tag` 必须为 `v{versionName}`。任一项不通过即拒绝该 Release（返回 5020），绝不把未校验的 URL 下发给 App。
4. 校验通过后的字段原样下发；`notes` 仅作为纯文本。

`update.json` 由发布脚本生成，结构如下：

```json
{
  "versionCode": 7,
  "versionName": "1.3.0",
  "minVersionCode": 6,
  "channel": "stable",
  "apkUrl": "https://gitee.com/<owner>/<repo>/releases/download/v1.3.0/SomniaStation-1.3.0.apk",
  "sha256": "<64 位小写十六进制>",
  "size": 56000,
  "notes": "纯文本更新说明",
  "publishedAt": "2026-12-11T12:00:00+08:00"
}
```

## 缓存与配置

按渠道做进程内缓存，默认 TTL 300 秒；同一渠道的并发请求只向上游发起一次。上游失败时，若存在 24 小时内的旧缓存则返回旧值（stale），否则返回 503 / 5020。

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `SOMNIA_APP_UPDATE_REPO` | `xiaoheiyaya/somnia_-station` | 公开 Release 仓库 `owner/repo`（`Somnia_Station`）。 |
| `SOMNIA_APP_UPDATE_CACHE_TTL` | `300` | 正常缓存秒数。 |
| `SOMNIA_APP_UPDATE_STALE_TTL` | `86400` | 上游失败时允许返回的旧缓存秒数。 |
| `SOMNIA_APP_UPDATE_ENABLED` | `1` | `0`/`false` 时接口返回 4040，停止新提示。 |

## 安全边界

- 后端只访问 `https://gitee.com` 的 API 与 Release 地址；资产重定向只允许 `gitee.com` / `foruda.gitee.com`，手动跟随最多 3 跳，每一跳都校验 HTTPS、主机白名单和解析后的公网地址；拒绝环回、私有、CGNAT 和保留地址。
- 连接超时 5 秒、读取超时 10 秒；`update.json` 响应上限 64 KB，Release 列表上限 1 MB，APK 声明大小上限 20 MB（与 App 下载上限一致）。
- 公开仓库无需 token；不在 App、公开仓库、日志或本接口中保存/返回 Gitee token。日志只记录渠道、tag、缓存命中和失败分类，不记录带签名的下载跳转 URL。
- 云端服务器必须允许出站 HTTPS 访问 `gitee.com` 与 `foruda.gitee.com`。Gitee 匿名 API 实测限额约 60 次/分钟/IP，后端缓存会显著降低实际请求量。

## App 侧对应约束

App 只接受本接口返回的 `apkUrl`，只允许 HTTPS 与 `gitee.com` / `foruda.gitee.com` 主机；下载后校验 `size`、SHA-256、APK 内 `versionCode` 和签名证书，再拉起系统安装器。签名不一致或校验失败时删除文件，不回退门店服务器镜像。详细流程见 [F-M015](../features/app/f-m015-app-update.md) 与 [ADR app-0008](../../adr/app-0008-in-app-update.md)。

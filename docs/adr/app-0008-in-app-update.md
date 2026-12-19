# ADR-0008（app）：商家 App 应用内更新：Gitee 公开 Release + 官方更新服务

| 状态 | Accepted（已实施并完成真实 Gitee 发布、真机覆盖升级，以及 2026-12-12 模拟器 SHA-256 篡改/签名不一致/下载失败/检查失败补验；签名密钥已轮换，旧版设备需卸载重装） | 日期 | 2026-12-11 | 范围 | Android 商家 App、官方后端、发布流程 |
| --- | --- | --- | --- | --- | --- |

## 背景

商家 App 是 Android WebView 外壳（`com.somnia.station`），页面由门店/云端后端同源托管。此前每次发版都要重新构建 APK，再通过下载入口、聊天或现场安装通知商家手动覆盖安装；App 没有版本检查，也没有更新提醒，旧版会长期停留在门店设备上。监听、桌台结算等原生能力一旦升级，只能依赖人工逐个设备重装。

计划 016 要求建立一条可持续、可运营、可验证签名的更新链路，同时保留现有安全边界：不引入静默安装、不做服务器镜像兜底、不向 App 或公开仓库放入任何 Gitee 凭据。

## 候选与对比

| 决策 | 候选与对比 | 结论 |
| --- | --- | --- |
| APK 分发源 | ① 门店服务器 `/download` 中转：可复用现有域名，但门店主机常在内网、无公网入口，且服务端升级与 App 分发耦合；② 官方云端服务器中转：可用，但增加带宽、存储与运维面，仍要自建版本元数据；③ Gitee 公开 Release 直链：匿名可下载、天然带版本/资产/预发布标记，后端只做元数据校验与缓存 | 选 ③；明确不做服务器镜像兜底 |
| 版本信息来源 | ① App 直接查 Gitee API：暴露发布结构，Gitee 限流直接打到设备，且 App 需要理解 Release 资产；② 官方后端统一校验并下发精简 JSON：可缓存、可统一拒绝非法清单、可紧急关闭 | 选 ②，固定 `GET /api/v1/app/update` |
| 更新服务地址 | ① 跟随门店当前服务器：门店可自定义/被篡改，旧 App 无法稳定查到官方版本；② 构建期固定官方地址 | 选 ②，构建参数 `update_service_base` |
| 渠道隔离 | ① 按账号/设备分组；② Gitee `prerelease` 对应的 stable/beta 两个渠道 | 选 ②；测试包与正式包同包名同签名，只切换构建渠道 |
| 安装方式 | ① 静默/Device Owner；② 应用内下载后拉起系统安装器，用户确认 | 选 ②；不申请设备所有者，不做静默安装 |

## 决策

1. **公开 Release 仓库**：维护人指定使用现有公开仓库 `xiaoheiyaya/somnia_-station`（显示名 `Somnia_Station`，源码已公开；可用 `SOMNIA_APP_UPDATE_REPO` 覆盖），不再新建独立产物仓库。发布只新增 Release 资产，每个 Release 至少含 `SomniaStation-{versionName}.apk`、`update.json`，可选 `.apk.sha256`；`update.json` 必填 `versionCode`、`versionName`、`minVersionCode`、`channel`、`apkUrl`、`sha256`、`size`。正式版 `prerelease=false`，测试版 `prerelease=true`；tag 固定为 `v{versionName}`。发布后资产不可变，修正只能发更高版本。
2. **官方更新服务**：App 构建期写入 `update_service_base`（默认 `https://123.207.16.185`）与 `update_channel`（`stable`/`beta`），不跟随门店服务器。后端 `GET /api/v1/app/update?channel=...` 从 Gitee Release 列表按 `prerelease` 过滤后按 `created_at` 取最新（Gitee 列表不保证最新在前）、下载并校验 `update.json`、确认 APK 资产存在后下发；按渠道缓存 300 秒，上游失败可返回 24 小时内旧缓存，否则 503。接口公开只读，不返回 token。
3. **App 检查与提示**：冷启动异步检查；自动检查最多 24 小时一次；设置页“检查更新”绕过自动节流。新版本弹窗展示版本号、安装包大小和纯文本说明；非强制更新可“稍后”，同一版本 24 小时内不再自动提示；`currentVersionCode < minVersionCode` 时强制更新，弹窗不可取消，只提供“立即更新”和“退出”，但不锁死 WebView。检查失败与“没有更新”区分：自动检查静默失败，手动检查提示失败。
4. **下载、校验与安装**：仅在用户点“立即更新”后下载到 App 私有缓存，先写 `.part`；只接受官方接口下发的 HTTPS `apkUrl`，重定向最多 5 跳且逐跳只允许 `gitee.com` / `foruda.gitee.com`。边下载边计算 SHA-256，校验 HTTP 状态、声明大小、实际大小、SHA-256 和 20 MB 上限；再用 `PackageManager.getPackageArchiveInfo` 校验 APK 内 `versionCode` 与签名证书和已安装 App 一致。校验失败删除文件并提示重试/打开 Gitee 页面。安装通过最小 `ContentProvider`（`authority=com.somnia.station.updates`、`exported=false`、`grantUriPermissions=true`）暴露 `content://`，拉起系统安装器；Android 8.0+ 未授权“安装未知应用”时引导到系统设置。厂商安装器不识别 content URI 时回退系统 `DownloadManager`，再失败引导浏览器打开 Gitee Release。
5. **数据保留与状态**：同包名同签名覆盖安装，保留已保存地址、登录态和本机监听数据；卸载会丢失这些本机数据（服务端订单不受影响）。SharedPreferences 保存 `last_check_at`、`snoozed_version_code`/`snooze_until`、已下载版本与路径；启动时清理超过 24 小时的旧 APK 与 `.part`。系统安装器没有可靠完成回调，App 在 `onResume` 重新读取自身版本：已变化则清理缓存并提示更新成功，未变化提示“安装未完成，可重试”。
6. **安全边界**：后端只访问 HTTPS 的 `gitee.com`，资产重定向只允许 `gitee.com`/`foruda.gitee.com`，逐跳校验主机并拒绝环回、私有、CGNAT、保留地址；连接超时 5 秒、读取超时 10 秒，`update.json` 上限 64 KB。App 同样只接受 HTTPS Gitee 主机。`notes` 按纯文本展示并限制长度，不渲染 HTML。App、公开仓库、日志和后端响应都不保存/返回 Gitee token 或带签名的跳转 URL。
7. **版本与首次上线**：`versionCode` 严格递增、发布后不复用；`versionName` 语义化，Gitee tag 为 `v{versionName}`。第一个带更新器的版本为 v1.3.0 / versionCode 7，旧版本无法自我更新，必须手动安装一次；从 v1.3.1 起验证自动链路。beta 的 `versionCode` 必须高于当前 stable；从 beta 回 stable 时若 stable 版本号更低，需要卸载重装并会丢失 App 本机数据。
8. **签名密钥轮换（2026-12-11）**：原 `somnia-cloud.jks` 口令不可得，维护人确认改用新密钥 `somnia-release-v2.jks`（别名 `somnia-release`，口令只存用户级环境变量）。v1.3.0/v1.3.1 使用新密钥；已安装 v1.2.1 及更早版本的设备因签名不一致无法覆盖更新，必须卸载旧版后手工安装 v1.3.0，本地数据丢失。v1.3.0 起以新密钥为基线，后续同签名覆盖更新保留数据；新密钥与口令须离线备份。

## 实施结果（2026-12-11，2026-12-12 补验）

- 公开仓库 `xiaoheiyaya/somnia_-station`（显示名 `Somnia_Station`）已发布 `v1.3.0`、`v1.3.1` 两个正式 Release，资产含 APK、`update.json`、SHA-256 文件；匿名下载验证通过。v1.3.1 APK SHA-256 `6485d692cca29a8fe614b7c0486ba704aff321d74f2358f2139991fe74b5e8fb`，新签名证书 SHA-256 `190da491a87fe746b46c833fb01d8cf7197f9d2c715935932b0317299a0395a7`。
- 云端 `/api/v1/app/update?channel=stable` 返回 v1.3.1/8；真机 Xiaomi 2410DPN6CC / Android 17 从 v1.3.0(7) 经真实 Gitee 下载、SHA-256/签名校验、MIUI 系统安装器覆盖升级到 v1.3.1(8)，登录态保留，设置页显示 v1.3.1，手动检查提示“已是最新版本”。
- 联调中发现并修复 Gitee Release 列表按创建时间升序返回导致取到旧版本的问题；后端改为按 `created_at` 取最新，测试 17 passed / 13 subtests。
- 强制更新用临时 stable Release（minVersionCode 高于当前版本）在真机验证“需要更新/退出/立即更新”不可取消弹窗，验证后删除。
- 2026-12-12 模拟器（API 35）+ 本地 HTTPS mock（测试签名包，不改动真实 Release）补验：SHA-256 篡改 →“安装包校验失败，请重试”且缓存清空；签名不一致 →“安装包签名不一致，请联系管理员”且缓存删除；资产 404 →“下载失败，请检查网络后重试”；更新服务不可达 →“检查更新失败，请稍后重试”；强制更新弹窗仅“退出/立即更新”。同时修复 `build_apk.ps1` 按 UTF-8 读取 Manifest（已发布 v1.3.1 中文标签乱码仅显示文案，下次发版修复）。真正取消安装、beta 设备侧真实 Release、正式包 `cache/updates` 直接复核及旧/新 H5 组合经用户确认不再补测；机型范围以实际使用的商家设备为准，不做多机型适配测试（2026-12-16 用户确认，原定的 Android 8/11/16 矩阵要求取消）。最终手机已重装官方 v1.3.1（8，stable），全新安装需重新登录。

## 后果

- 收益：商家可在 App 内完成检查、下载、校验和覆盖安装；发布方通过 Gitee Release 管理版本，后端统一校验并缓存；stable/beta 可并行测试；强制更新、稍后提示、失败重试与签名校验都有明确口径。
- 代价与风险：官方更新服务当前使用纯 IP + Let's Encrypt 短效证书，IP 变更后旧 App 无法再查更新，需纳入发布运维（建议后续换稳定域名）；Gitee 不可用/限流时只能重试或打开 Gitee 页面，明确不做服务器镜像兜底；签名密钥已轮换，旧版设备必须卸载重装并丢失本机数据；新密钥丢失将再次阻断后续更新；小米等厂商可能追加“风险应用/纯净模式”确认，无法完全静默；首次上线必须人工安装 v1.3.0。
- 跟进：`docs/spec/features/app/f-m015-app-update.md` 记录验收用例；`docs/spec/api/backend-app-update.md` 为正式接口契约；发布步骤与检查表见 `docs/install-package.md`；执行结果登记在 `docs/spec/changes/app/016-商家App更新系统.md` 与 `docs/spec/changes/backend.md`。发布使用公开源码仓库，本次工作区改动尚未推送，Gitee 自动源码归档与 APK 源码不一致；维护人推送源码后应发更高版本重新归档。

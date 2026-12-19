# F-M015：商家 App 更新（检查、下载、校验与覆盖安装）

> 上游：用户需求、[计划 016](../../../plan/016-商家App更新系统.md)、[ADR app-0008](../../../adr/app-0008-in-app-update.md)、[正式接口](../../api/backend-app-update.md)｜状态：已实施并完成真实 Gitee 发布、真机覆盖升级、强制更新弹窗（2026-12-11）以及模拟器 + 本地 mock 的 SHA-256 篡改/签名不一致/下载失败/检查失败补验（2026-12-12）；签名密钥已轮换，v1.2.1 及更早设备需卸载重装；真正取消安装/beta 设备侧经用户确认不再补测；2026-12-19 已发布并部署 v1.3.2（versionCode 9，补齐 `VIBRATE` 权限与中文标签，源码已推送 `main` 后建 tag，详见 [install-package.md](../../../install-package.md) §9.6）；真机 v1.3.1→v1.3.2 检查/下载/覆盖安装与 §9.3 真机条目待用户操作｜范围：商家 Android App（`com.somnia.station`）、官方更新服务与发布产物

## 1. 目标与范围

给商家 App 增加一条可持续的更新链路：发现更新 → 提示 → 下载 → 校验 → 拉起系统安装器 → 同签名覆盖安装并保留本机数据。只覆盖商家 Android APK；服务端安装包、云端后端部署、顾客端 Flutter Web、商家 H5 独立更新、iOS、静默安装、差分更新、灰度百分比和服务器镜像兜底都不在范围内。

## 2. 版本与渠道

1. `versionCode` 为严格递增正整数，发布后不得复用；`versionName` 使用语义化版本（如 `1.3.0`、`1.3.1-beta.1`）。
2. Gitee tag 固定 `v{versionName}`；正式 Release `prerelease=false`（stable），测试 Release `prerelease=true`（beta）。
3. App 构建期写入两个资源：`update_service_base`（官方更新服务，默认 `https://123.207.16.185`）和 `update_channel`（`stable` 默认 / `beta`）。正式包只查 stable，测试包只查 beta；两者同包名、同签名，可互相覆盖安装。
4. 当前基线 v1.2.1 / versionCode 6；第一个带更新器的版本为 v1.3.0 / versionCode 7，必须手动安装一次。因原部署签名库口令不可得，v1.3.0/v1.3.1 已改用新密钥 `somnia-release-v2.jks`；已安装 v1.2.1 及更早版本的设备签名不一致，必须卸载旧版后手工安装 v1.3.0（本地数据丢失），从 v1.3.0 起同签名可自动更新。beta 的 `versionCode` 必须高于当前 stable；从 beta 回 stable 时若 stable 版本号更低，需要卸载重装（丢失 App 本机数据）。

## 3. 检查与提示

1. 冷启动 WebView 加载后异步检查，不阻塞登录与首屏；失败静默。
2. 自动检查节流：读取 `last_check_at`，不足 24 小时跳过；只有成功拿到响应（含“没有更新”）才更新 `last_check_at`。设置页手动检查绕过节流。
3. 请求 `GET {update_service_base}/api/v1/app/update?channel={update_channel}`，`User-Agent: SomniaStationUpdater/1.0`，连接/读取超时 5/8 秒；只接受 HTTPS 官方地址。
4. 解析并校验字段（类型、长度、`sha256`、`size`、`minVersionCode <= versionCode`、`channel` 一致、`apkUrl` 为 HTTPS Gitee Release 地址），比较 `versionCode`：不高于当前版本为“没有更新”；高于则提示。
5. 弹窗展示版本号、安装包大小、纯文本更新说明（过长截断）、“立即更新”/“稍后”。非强制更新点“稍后”或返回键后记录 `snoozed_version_code` 与 `snooze_until = now + 24h`，同一版本 24 小时内不再自动提示；手动检查不受“稍后”影响。
6. 强制更新：`currentVersionCode < minVersionCode` 时弹窗不可取消，只提供“立即更新”和“退出”；不锁死 WebView，下载失败可重试。仅用于契约不兼容或安全修复。
7. 设置页入口由 H5 通过受信任页面的 JS 桥调用 `SomniaApp.checkUpdate()`；仅当 `window.SomniaApp && typeof window.SomniaApp.checkUpdate === 'function'` 时显示版本卡片，旧 APK 隐藏入口。新 APK 配旧 H5 时启动检查仍然生效。

## 4. 下载与校验

1. 只在用户点“立即更新”后下载；显示水平进度与“取消”按钮。
2. 下载到 App 私有缓存 `cache/updates/`，先写 `.part`，完成并校验后改名；磁盘空间不足提前失败。
3. 只接受官方接口下发的 HTTPS `apkUrl`；手动跟随重定向最多 5 跳，每一跳只允许 `gitee.com` / `foruda.gitee.com`，拒绝其它主机、用户信息和降级到 HTTP。
4. 边下载边计算 SHA-256，校验 HTTP 状态、`Content-Length`（若有）、实际总大小、`update.json.size`、SHA-256、20 MB 上限。失败删除临时文件，提示“下载失败”或“安装包校验失败”，提供“重试”和“打开 Gitee 页面”；不请求门店服务器镜像。
5. 下载的 APK 文件名来自 `apkUrl` 末段并做字符白名单清洗；Provider 只允许读取缓存目录内的 `.apk`。

## 5. 签名校验与安装

1. 用 `PackageManager.getPackageArchiveInfo` 读取 APK 的包名、`versionCode` 和签名证书：包名必须等于当前应用；APK 内 `versionCode` 必须等于接口下发的 `versionCode`；签名证书集合必须与已安装 App 完全一致。不一致删除文件并提示“安装包签名不一致，请联系管理员”。
2. Android 8.0+ 检查 `canRequestPackageInstalls()`；未授权时弹窗说明并跳转 `Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES`（带当前包名），返回后重新检查并继续安装。
3. 安装文件经最小自定义 `ContentProvider`（`com.somnia.station.updates`，`exported=false`，`grantUriPermissions=true`）暴露为 `content://`，Intent 使用 `application/vnd.android.package-archive` 与 `FLAG_GRANT_READ_URI_PERMISSION`。
4. 厂商安装器不识别 content URI 时，回退系统 `DownloadManager`（记录下载 ID，由 `UpdateInstallReceiver` 在 `ACTION_DOWNLOAD_COMPLETE` 后拉起安装器）；再失败提示用浏览器打开 Gitee Release 页面手动安装。
5. 系统安装器没有可靠的“安装完成”回调：App 在 `onResume` 重新读取自身版本。版本已变化则清理缓存、“稍后”状态与待安装标记并提示更新成功；未变化提示“安装未完成，可重试”。
6. 启动时清理超过 24 小时的旧 APK 与 `.part` 文件。

## 6. 状态与日志

1. SharedPreferences 保存 `last_check_at`、`snoozed_version_code`、`snooze_until`、`downloaded_version_code`、下载路径、`pending_install_version_code`、DownloadManager 下载 ID。
2. 成功覆盖安装后新版本启动时版本号已变化，旧的“稍后”状态自然失效；安装成功会主动清理。
3. 日志只记录版本号、阶段（检查/下载/校验/安装）和结果分类，不记录密码、token、完整签名下载 URL。

## 7. 构建与发布

1. `build_apk.ps1`：新增 `-UpdateChannel stable|beta`、`-UpdateServiceBase https://...`，写入临时 `strings.xml`；`-ServerBase`、证书锁定参数保持不变。
2. `build_apk.sh`：对应环境变量 `SOMNIA_UPDATE_CHANNEL`、`SOMNIA_UPDATE_SERVICE_BASE`，以及 `SOMNIA_SERVER_BASE`、`SOMNIA_APK_CERT_SHA256`；构建前校验 HTTPS 源并生成 `build/res/values/strings.xml`。
3. `scripts/make_update_manifest.py` 由 APK 计算 SHA-256/大小并生成 `update.json`；发布时上传 APK、`update.json`（可选 `.sha256`），核对渠道、tag、大小与哈希。
4. 发布后等待后端缓存过期或重启服务，调用 `/api/v1/app/update?channel=...` 核对；stable 与 beta 不串版本。

## 8. 验收标准

| 编号 | 场景 | 预期 | 证据 |
| --- | --- | --- | --- |
| U-1 | 已是最新版本，冷启动 | 不弹窗，页面正常 | 真机 v1.3.1 冷启动/手动检查无更新，日志 `update check: no update`，无弹窗 |
| U-2 | 有新版本，冷启动 | 弹窗显示版本、大小、说明；“稍后”可关闭 | 真机真实 Gitee：v1.3.0 冷启动弹窗“发现新版本 / 1.3.1（72 KB）/ 更新说明”，提供“稍后 / 立即更新” |
| U-3 | 点“稍后”后 24 小时内再次冷启动 | 同一版本不再弹 | 真机验证：点“稍后”后强杀重启，24 小时内无自动检查/弹窗；手动检查仍可弹出 |
| U-4 | 设置页点“检查更新” | 绕过 24 小时节流；无更新/失败有明确提示 | 真机真实 Gitee：手动检查弹出更新窗；v1.3.1 手动检查提示“已是最新版本”；失败提示在 mock/异常场景验证 |
| U-5 | 当前版本低于 `minVersionCode` | 弹窗不可取消，只能“立即更新”或“退出” | 真机已验证：临时 stable v1.3.2-force-test（code 9 / min 9）弹出“需要更新 / 当前版本过低 / 退出 / 立即更新”，无“稍后”，退出可关闭 App；临时 Release 已删除。模拟器 + 本地 mock 再次验证同样弹窗与按钮（2026-12-12） |
| U-6 | 下载成功 | 进度可见；SHA-256、大小、APK 内版本号校验通过 | 真机真实 Gitee：日志 `download start` → `download verified versionCode=8`，随后拉起系统安装器 |
| U-7 | SHA-256 被篡改 | 拒绝安装，删除文件，提示校验失败 | 模拟器 + 本地 HTTPS mock：篡改期望 SHA-256 后下载官方 APK，提示“安装包校验失败，请重试”，`cache/updates` 清空（2026-12-12） |
| U-8 | APK 签名与已安装 App 不一致 | 拒绝安装，提示联系管理员 | 模拟器 + 本地 mock：测试签名包配官方 v1.3.1 APK（同包名、同 versionCode），提示“安装包签名不一致，请联系管理员”，缓存删除（2026-12-12） |
| U-9 | 未授权“安装未知应用” | 引导到系统设置；授权返回后可继续 | 真机验证：未授权时系统跳转“安装未知应用”设置页，授权返回后继续扫描/安装 |
| U-10 | 安装成功 | 系统安装器完成覆盖；冷启动版本号更新；地址、登录态、监听数据保留 | 真机真实 Gitee：v1.3.0(7) → v1.3.1(8) 同签名覆盖安装，`dumpsys package` 1.3.1/8，登录态保留并回到工作台 |
| U-11 | 安装被取消/失败 | 回到 App，提示“安装未完成，可重试”，不崩溃 | 尝试时 MIUI 安装器按返回键仍完成临时测试包装载，取消路径无法稳定复现；用户于 2026-12-12 确认不再补测，按已接受风险关闭（`onResume` 版本检测与重试提示代码保留） |
| U-12 | Gitee 不可达/超时 | 提示检查或下载失败，可重试或打开 Gitee 页面；其他功能可用 | 模拟器 + 本地 mock：资产 404 时提示“下载失败，请检查网络后重试”（重试/打开 Gitee）；服务不可达时手动检查提示“检查更新失败，请稍后重试”，页面继续可用（2026-12-12） |
| U-13 | stable 包 + beta Release 存在 | stable 包不提示 beta | 后端渠道选择 + `update_channel`；pytest `test_stable_and_beta_select_their_own_prerelease`；真实 beta Release 未发布，用户确认不再补测 |
| U-14 | beta 包 + beta Release | beta 包收到 beta；测试账号进入隔离测试门店 | 后端渠道隔离与 App `update_channel` 构建期常量已验证；真实 beta Release/设备侧未发布，用户确认不再补测 |
| U-15 | App 连接旧版/本地服务器 | 更新检查仍访问官方更新服务 | 固定 `update_service_base`；代码审查 |
| U-16 | 旧 APK + 新 H5 | 设置页隐藏“检查更新”，不报错 | `typeof checkUpdate === 'function'` 能力检测 |
| U-17 | 新 APK + 旧 H5 | 启动检查仍生效；设置页无入口但不影响使用 | 启动检查独立于 H5（代码路径）；未用旧 H5 实测 |
| U-18 | 更新后再次启动 | 不再提示同一版本；清理旧安装包缓存 | 本地 mock 已验证 `cache/updates` 清理；正式 release 未 run-as 复核，用户确认不再补测 |

真实发布与真机补充（2026-12-11，Xiaomi 2410DPN6CC / Android 17）：公开仓库 `xiaoheiyaya/somnia_-station`（显示名 `Somnia_Station`）已发布 `v1.3.0`、`v1.3.1`，匿名下载 APK/`update.json` 与 SHA-256 校验通过；云端 `/api/v1/app/update?channel=stable` 返回 v1.3.1/8。因原部署签名库口令不可得，经维护人确认改用新密钥 `somnia-release-v2.jks`（别名 `somnia-release`，口令只存用户环境变量）；已安装的 v1.2.1 因签名不一致无法覆盖，已在真机卸载后手工安装 v1.3.0（本地数据丢失），这是本次轮换的已知代价。真机流程：v1.3.0(7) 冷启动弹窗提示 v1.3.1；“稍后”后 24 小时内重启不再自动提示；手动检查绕过“稍后”弹出更新窗；未授权安装时系统跳转“安装未知应用”设置，授权返回后继续；日志 `download start` → `download verified versionCode=8`；MIUI 系统安装器完成覆盖安装；`dumpsys package` 为 1.3.1/8，登录态保留并回到工作台；设置页显示“当前版本 v1.3.1”，手动检查提示“已是最新版本”（日志 `update check: no update`）。强制更新另用临时 stable v1.3.2-force-test（code 9 / min 9）验证：弹窗“需要更新 / 当前版本过低 / 退出 / 立即更新”，无“稍后”，退出可关闭 App；验证后删除临时 Release/tag。取消安装尝试时 MIUI 安装器按返回键仍安装了临时测试包 `1.3.2-cancel-test`，因此取消路径未验证；已删除临时 Release/tag、卸载测试包并重装正式 v1.3.1，重装后登录态清空、需要重新登录。2026-12-12 补验（模拟器 API 35 + 本地 HTTPS mock，测试签名包，未改动真实 Release）：SHA-256 篡改 → “安装包校验失败，请重试”且缓存清空；签名不一致 → “安装包签名不一致，请联系管理员”且缓存删除；Gitee 资产 404 → “下载失败，请检查网络后重试”；更新服务不可达 → 手动检查提示“检查更新失败，请稍后重试”；强制更新弹窗仅“退出/立即更新”。用户确认不再补测 beta 设备侧真实 Release、真正取消安装提示、正式包 `cache/updates` 直接复核及旧/新 H5 组合，按已接受风险关闭。2026-12-16 用户确认不做多机型适配测试：机型范围以实际使用的商家设备为准，原定的 Android 8/11/16 矩阵要求取消。最终手机已卸载并重装官方 v1.3.1（versionCode 8，stable，官方服务 `https://123.207.16.185`），全新安装需重新登录。

## 9. 安全与限制

- 不把 `notes` 当 HTML 渲染；按纯文本展示并限制长度。
- Release 资产只放 APK、`update.json`、校验文件；密钥、部署配置和内部文档不进入 Release（发布仓库为维护人指定的公开源码仓库 `Somnia_Station`）。
- 更新接口公开、无需登录，不返回密钥；App、公开仓库、日志都不保存 Gitee token。
- 系统安装器与厂商风险确认无法绕过；无法静默安装或自动降级。新签名密钥与口令须离线备份；丢失将再次阻断后续更新。旧密钥 `somnia-cloud.jks` 口令不可得，已停用。

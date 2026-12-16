# 安装包使用说明

> 本文前面的 1.0.0 安装包及截图为历史版本记录。当前监听开关版本应按文末构建说明重新构建并部署；旧包不会自动获得新原生授权功能。

`app/backend/release/` 下三个产物，按端选：

| 文件 | 大小 | 适用场景 |
| --- | --- | --- |
| `SomniaStation-Setup-0.1.0.exe` | ≈19 MB | **门店电脑（服务端）**：双击安装 → 桌面图标 → 开机自启，不装 Python |
| `SomniaStation-portable-0.1.0.zip` | ≈10 MB | **临时演示 / U 盘**：解压双击即用，不写注册表 |
| `SomniaStation-1.0.0.apk` | ≈41 KB | **商家手机**：安卓安装包，装完直进工作台登录页，地址由构建配置或自动发现提供；也可选择不装（PWA 添加到桌面） |

服务端两个包都自带完整后端（FastAPI + SQLite）与全部页面，目标机器**不需要安装 Python 或任何运行库**；APK 里是 WebView 外壳，业务逻辑仍在门店电脑上，所以**必须先装服务端**。

## 一、安装（Windows）

1. 双击 `SomniaStation-Setup-0.1.0.exe`；
2. 选择安装位置（默认 `%LOCALAPPDATA%\Programs\SomniaStation`，无需管理员权限）；
3. 勾选：桌面快捷方式（默认）、开机自动启动（门店建议勾）、放行防火墙 8000 端口（**手机要访问必须放行**，这一步需要管理员权限，失败时窗口里会给出可复制的命令）；
4. 点「开始安装」→ 完成后自动启动并打开浏览器，页面进入商家工作台。

安装完成后：

| 入口 | 地址 |
| --- | --- |
| 顾客点餐页 | `http://<电脑IP>:8000/t/<桌台码>` |
| 商家工作台 | `http://<电脑IP>:8000/m/` |
| 接口文档 | `http://127.0.0.1:8000/api/docs` |

账号：统一商家账号 `manager / manager123`（统一商家账号方案，店员角色账号已随方案移除，旧 `staff` 凭据不可用；首次启动自动写入演示门店与 6 张桌台，另有隔离测试员 `test / test123?`）。

## 二、手机端安装（两种方式，任选）

### 方式 A：装 APK（推荐给商家的日常使用）

1. 装好服务端并让它运行；
2. 手机上打开 `http://<电脑IP>:8000/download/SomniaStation.apk` 下载并安装（首次会提示"未知来源"，允许即可）；
3. 打开「Somnia 点餐」：直接进入工作台登录页，App 内无手动填地址界面。地址由构建时配置的默认地址提供（也可由 `somnia://` 深链预先写入）；连不上时对话框提供「重试」和「自动发现」——自动发现向局域网广播问一句"门店电脑在哪"，服务端回自己的地址，找到即自动保存并重连，失败时给出网络排查提示；
4. 登录统一商家账号 `manager/manager123`。

App 里已经处理了 WebView 的几个坑：`window.confirm`（接单/出餐的二次确认）走原生对话框、菜品图片上传走系统相册、返回键走网页历史、`usesCleartextTraffic` 允许内网 HTTP。

**门店可以用一张自定义二维码让员工免配置**：`somnia://open?base=http://192.168.1.10:8000`（App 支持这个深链，微信/相机扫码后在浏览器里点开会拉起 App）。也可以命令行直接注入：

```bash
adb shell am start -a android.intent.action.VIEW -d "somnia://open?base=http://192.168.1.10:8000"
```

### 方式 B：不装 App（PWA 添加到桌面）

顾客侧本来就无需安装：扫码即用。商家手机也可以：

- **Android（Chrome / Edge / 华为浏览器）**：打开 `http://<电脑IP>:8000/m/` → 右下角「📲 安装到桌面」；
- **iOS（Safari）**：分享 →「添加到主屏幕」；
- **微信内置浏览器**：右上角「…」→「在浏览器打开」，再按上面步骤。

Service Worker 只缓存页面壳，`/api/*` 直连，断网只是界面能打开、数据仍取最新。

> 手机与门店电脑必须在同一 Wi-Fi。二维码地址优先使用 `SOMNIA_PUBLIC_BASE_URL`，否则使用访问时的地址。用 `127.0.0.1` 生成的码手机扫不开，请使用手机可访问的局域网地址打开工作台，或配置公开地址，然后重新获取并打印二维码。

## 三、静默安装 / 批量部署

```bat
:: 静默安装到指定目录（适合连锁门店批量部署、远程运维）
SomniaStation-Setup-0.1.0.exe /silent /dir=D:\SomniaStation

:: 静默安装且不放行防火墙、不设开机自启、不立即启动
SomniaStation-Setup-0.1.0.exe /silent /no-firewall /no-autostart /no-launch

:: 静默卸载（保留订单数据）
SomniaStation-Setup-0.1.0.exe /silent /uninstall

:: 静默卸载并删除数据
SomniaStation-Setup-0.1.0.exe /silent /uninstall /keep-data=false
```

| 参数 | 含义 |
| --- | --- |
| `/silent` | 无界面执行（也可写 `--silent`） |
| `/dir=<路径>` | 安装目录，默认 `%LOCALAPPDATA%\Programs\SomniaStation` |
| `/no-desktop` | 不创建桌面快捷方式 |
| `/no-autostart` | 不设置开机自启（默认设置） |
| `/no-firewall` | 不尝试放行防火墙 |
| `/no-launch` | 安装后不启动 |
| `/uninstall` | 执行卸载 |
| `/keep-data=true\|false` | 卸载时是否保留 `data`（默认 true） |

## 四、安装后的目录与数据

```
%LOCALAPPDATA%\Programs\SomniaStation\
├── SomniaStation.exe      服务端主程序
├── SomniaStation.exe --stop   停止服务（或任务管理器结束进程）
├── uninstall.exe          卸载程序（也可从「设置 → 应用」卸载）
├── static\                顾客端 Flutter 构建（flutter/）/ 商家工作台（merchant/）/ 图标；商家工作台文案可自行改，刷新即生效，顾客端改动需重新构建（见 web/README.md）
└── data\
    ├── somnia.db          SQLite 数据库（订单、菜品、桌台、账号）
    ├── uploads\           菜品图片
    ├── logs\server.log    运行日志（排查问题时看这里）
    └── server.port        实际监听端口（8000 被占用时自动顺延）
```

- **备份**：停服务后复制整个 `data\` 目录；
- **重置演示数据**：停服务 → 删除 `data\somnia.db*` → 重新启动；
- **换端口**：`SomniaStation.exe --port 8080`；
- **开机自启项**：`HKCU\Software\Microsoft\Windows\CurrentVersion\Run\SomniaStation`（卸载会清除）。

## 五、升级

直接运行新版安装包 → 检测到已安装会显示「更新/修复安装」→ 覆盖程序文件，**`data` 目录原样保留**（订单与菜品不丢）。

## 六、常见问题

| 现象 | 处理 |
| --- | --- |
| APK 装上后"连不上门店" | ① 服务端是否在运行；② 手机与电脑是否同一 Wi-Fi（公司网/酒店网可能开 AP 隔离）；③ 在提示框点「自动发现」搜索门店电脑；④ 手机浏览器能打开 `http://电脑IP:8000/m/` 说明网络通，问题在 App 内保存的地址——用 `somnia://` 深链传入正确地址或由部署方重新构建 APK |
| APK 安装被拦「未知来源」 | 安卓默认策略：设置 → 安全 → 允许该浏览器/文件管理器安装未知应用；这是**自签名**安装包，不走应用商店 |
| APK 打不开相机扫码 | 本版没做扫码：门店地址由构建配置、`somnia://` 深链或「自动发现」提供，App 内无手动输入；顾客扫码仍用手机自带相机 |
| 想换成 iOS 版 | iOS 需要 Mac 签名环境（开发者证书 + Xcode），当前提供 PWA 方案：Safari 添加到主屏幕，功能等同（后台提醒受 iOS 限制） |
| 安装窗口看着"没有安装按钮" | 已修复（v0.1.0 之后构建）：按钮固定在窗口底部，窗口高度按内容 + 屏幕 + DPI 缩放自适应；1366×768 的小屏会自动压缩日志区。**如果你手上的安装包是本条修复之前的，请用最新构建重装**。排查可用 `%TEMP%\somnia-installer.log` |
| 双击安装包，Windows 提示「已保护你的电脑」 | SmartScreen 对未签名程序的默认提示 →「更多信息」→「仍要运行」。正式对外分发前建议购买代码签名证书 |
| 手机打不开 `http://电脑IP:8000/m/` | 防火墙未放行（用管理员 PowerShell 执行安装时给出的命令），或手机与电脑不在同一网段 / 路由器开了 AP 隔离 |
| 安装时提示防火墙放行失败 | 安装程序无管理员权限：右键「以管理员身份运行」重装，或手动执行日志里的 `New-NetFirewallRule …` |
| 杀毒软件报可疑 | PyInstaller 打包的 exe 偶发误报；可加白名单，或改用绿色版 zip 并在主机上装 Python |
| 装了但桌面没图标 | 安装时取消了「创建桌面快捷方式」；从开始菜单「Somnia Station」进入，或重装勾选 |
| 端口 8000 被占用 | 程序会自动顺延到 8001，实际端口见 `data\server.port` 与日志首行 |
| 卸载后目录还在 | 卸载程序会延迟 2 秒自删（正在运行的 exe 无法立刻删除）；若 `data` 选了保留，目录会留下数据 |
| 想给多台门店电脑用 | 每台装一份即可（各自独立数据库）；要共用一份数据，请把后端部署到一台主机，其它机器只开浏览器 |

## 七、APK 是怎么做出来的（可复现）

- 源码：`app/backend/mobile/`（`app/src/com/somnia/station/MainActivity.java` + `AndroidManifest.xml` + 图标资源）
- 构建：`bash app/backend/mobile/build_apk.sh`，**不依赖 Gradle** —— 用 build-tools 的 `aapt2 → javac → d8 → zipalign → apksigner` 手工链路出包
- 依赖：JDK 17 + Android SDK 的 `build-tools` 与 `platforms/android-34`，工具链根目录用环境变量 `SOMNIA_ANDROID_TOOLCHAIN` 指定
- 签名：由部署方保管的签名库与环境变量 `SOMNIA_APK_STORE_PASSWORD` / `SOMNIA_APK_KEY_PASSWORD`（`build_apk.sh` 亦可用 `SOMNIA_ANDROID_KEYSTORE` / `SOMNIA_ANDROID_KEY_ALIAS` 指定）；签名库与口令须离线备份，不提交仓库

包信息（历史 1.0.0；当前 v1.3.0 构建见 §九）：`com.somnia.station` · versionName `1.0.0` · minSdk 21（Android 5.0+）· targetSdk 34 · ≈41 KB。
SHA256（历史 1.0.0）：`f454fa28961e4ee086889c82270541fcadcbc4ef6478222106f91293eaf0dc9f`

## 八、APK 验证记录（Android 模拟器实测）

在 Android 11（API 30，x86_64）模拟器里安装同一份 `SomniaStation-1.0.0.apk`，逐项验证：

| 用例 | 结果 |
| --- | --- |
| 安装 + 冷启动 | ✅ `adb install` 成功（旧版行为：首启进入"填写门店地址"页；新版已改为直进工作台登录页，见下文监听构建说明） |
| 深链配置地址 | ✅ `somnia://open?base=http://10.0.2.2:8000` → 保存并直接打开工作台 |
| WebView 加载工作台 | ✅ 登录页 / 订单页 / 菜品页与浏览器端一致 |
| 账号登录（manager） | ✅ 进入订单列表，顶部「待处理 N」角标正确 |
| `window.confirm` 二次确认 | ✅ 弹出原生对话框「确认 / 确认接单? / 取消 · 确定」 |
| 接单写入后端 | ✅ 点「确定」后后端订单 `pending_accept → cooking`（制作中 3→4） |
| 页签切换 / 自动刷新 | ✅ 订单 ↔ 菜品切换正常，列表随轮询更新 |

截图：`docs/screenshots/16-apk-setup.png` … `20-apk-dishes.png`。


## Android 内置通知监听构建与验收

Android 监听版本源码位于 `mobile/app/`，要求 Android 6.0（API 23）及以上。Windows 可使用 `mobile/build_apk.ps1`，指定 Android SDK 34、JDK 17、签名库、别名和输出路径；`-ServerBase` 指定构建时的可信 HTTPS 工作台地址，默认 `https://10.96.175.252:8000`，部署时应改为实际地址并同步服务端与证书配置。更换部署地址不依赖商家输入：由部署方重新构建 APK 或通过 `somnia://` 深链传入；App 内无手动填地址入口，已有安装保存的旧地址在连接失败时用「自动发现」或深链更新，更换地址或端口后旧会话失效、须重新登录。通过进程环境变量 `SOMNIA_APK_STORE_PASSWORD` 与 `SOMNIA_APK_KEY_PASSWORD` 提供密码，不要写入仓库。使用公认可信 HTTPS 证书时无需配置额外 CA；局域网自建测试证书可显式指定 `TrustedCaFile` 和 `TrustedDomain`，仅对该域名或 IP 增加信任，不能将测试 CA 当作正式生产配置。签名库须安全备份，否则不能保留数据覆盖安装。

监听事件、核对与审计记录暂定长期保留、不自动删除；部署时应保护并备份数据库，预留存储空间。保留策略若需调整，先评估去重、离线重传和对账影响。

旧配对版本曾在一台 Android 16 小米设备上安装并验证权限开启、设备配对、心跳在线、权限关闭后的心跳超时离线、重新授权及更新安装后的重连；并通过临时测试包在手机上直接向通知服务注入合成样例，验证隔离 Vmq 和临时后端的签名回调及重复更新核对。另用隔离测试包名映射验证了 Android 系统发布和投递合成通知；上述测试均非真实支付应用的系统通知。尚未进行真实支付账户到账和通知样本验收，不应据此声称监听可靠或用于正式商用。

2026-12-10：云端部署（`https://123.207.16.185`）的安装包已重建为 v1.2.1（versionCode 6，minSdk 23，targetSdk 34，约 53 KB），内置该地址且不烘焙证书指纹（新服务器使用公开可信证书），已放入固定文件名的两个槽位 `app/backend/static/download/SomniaStation-1.0.0.apk` 与 `app/backend/release/SomniaStation-1.0.0.apk`——`/download/SomniaStation.apk` 现在提供的就是这个版本；上文 1.0.0 的包信息与 SHA256 仅对应历史版本。签名库由部署方在本机保管并须备份（不是上文的 `somnia-release.jks`），与测试手机上原先安装的 v1.2.0 是同一把钥匙，因此可原位覆盖安装；装有其它签名（如 1.0.0）的手机需先卸载再装。真机（小米 2410DPN6CC / Android 17）验证：原位覆盖安装后已保存地址与登录态保留，冷启动直连、退出重登、接单 / 出餐完成的原生二次确认、桌台码与结算预览抽屉均正常；收款监听的配对、真实收款码核验与到账验收尚未完成。

## 九、商家 App 更新系统（v1.3.0 起）

v1.3.0 / versionCode 7 起，商家 App 内置检查、下载、校验和系统安装器覆盖安装。**第一个带更新器的版本必须手动安装一次**；旧版本无法自我更新。完整验收与安全边界见 [F-M015](spec/features/app/f-m015-app-update.md) 和 [ADR app-0008](adr/app-0008-in-app-update.md)。

### 9.1 版本号、渠道与构建

1. `versionCode` 严格递增、发布后不复用；`versionName` 使用语义化版本（`1.3.0`、`1.3.1-beta.1`）；Gitee tag 固定 `v{versionName}`。
2. 正式包 `prerelease=false`、`update_channel=stable`；测试包 `prerelease=true`、`update_channel=beta`。两者使用**相同包名、相同签名**，可互相覆盖安装；beta 的 `versionCode` 必须高于当前 stable。
3. App 内固定访问官方更新服务（默认 `https://123.207.16.185`），不跟随门店服务器；构建时必须显式核对 `update_channel` 与 `update_service_base`。

PowerShell（Windows）：

```powershell
$env:SOMNIA_APK_STORE_PASSWORD = '<从密钥服务读取>'
$env:SOMNIA_APK_KEY_PASSWORD = '<从密钥服务读取>'
powershell -File app/backend/mobile/build_apk.ps1 `
  -AndroidSdk "$env:ANDROID_SDK_ROOT" -JavaHome "C:\Program Files\Java\jdk-17" `
  -KeyStore "<签名库路径>" -KeyAlias "<别名>" -OutputApk "build/SomniaStation-1.3.0.apk" `
  -ServerBase https://123.207.16.185 `
  -UpdateChannel stable -UpdateServiceBase https://123.207.16.185
```

bash（Linux/macOS/云构建）：

```bash
# 签名库与口令由部署方保管，从密钥服务/进程环境读取，不写入仓库
export SOMNIA_ANDROID_KEYSTORE=/安全路径/somnia-release.jks
export SOMNIA_ANDROID_KEY_ALIAS=somnia
export SOMNIA_APK_STORE_PASSWORD="$(从密钥服务读取)"
export SOMNIA_APK_KEY_PASSWORD="$(从密钥服务读取)"

SOMNIA_UPDATE_CHANNEL=beta \
SOMNIA_UPDATE_SERVICE_BASE=https://123.207.16.185 \
SOMNIA_SERVER_BASE=https://123.207.16.185 \
bash app/backend/mobile/build_apk.sh
```

`build_apk.sh` 默认输出 `SomniaStation-{versionName}.apk`（与 Gitee Release 资产名一致）；stable/beta 请在独立目录构建或用 `SOMNIA_APK_OUTPUT` 指定不同路径，避免互相覆盖。构建后核对：

```bash
aapt2 dump badging <apk> | grep -E "package|versionCode|versionName"
aapt2 dump resources <apk> | grep -E "update_channel|update_service_base|default_server_base"
apksigner verify --verbose <apk>
```

正式发版前必须确认：`versionCode` 比已发布最大值 +1、渠道与 `prerelease` 一致、更新服务地址为官方 HTTPS、签名库与手机上已安装版本一致。签名库丢失将导致所有设备无法覆盖更新；签名库和口令只从环境变量或密钥服务读取，不写入仓库。

### 9.2 生成 update.json

```bash
python scripts/make_update_manifest.py \
  --apk build/SomniaStation-1.3.0.apk \
  --version-code 7 --version-name 1.3.0 \
  --channel stable --min-version-code 6 \
  --notes "修复……；新增……" \
  --repo <owner>/somnia_-station \
  --sha256-file
```

脚本按 APK 全文件计算 SHA-256 与字节大小，生成 `update.json`（必要时同时生成 `.apk.sha256`）。`minVersionCode` 必填：通常填当前 stable 的 `versionCode`，只有契约不兼容或安全修复需要强制更新时才提高，且不得大于 `versionCode`。`notes` 为纯文本，不超过 2000 字。

### 9.3 Gitee 公开 Release 发布检查表

1. 使用维护人指定的公开仓库 `xiaoheiyaya/somnia_-station`（显示名 `Somnia_Station`，默认分支 `main`）。该仓库同时承载源码，因此发布只新增 Release 资产：每个 Release 只上传 APK、`update.json` 和校验文件；不把密钥、部署配置或内部文档放入 Release 资产。
2. 创建 tag `v{versionName}`，上传 `SomniaStation-{versionName}.apk`、`update.json`、可选 `.apk.sha256`；正式版取消“预发布”，测试版勾选“预发布”。
3. 匿名验证：退出登录/无 Cookie 下载 APK 与 `update.json` 成功；核对 SHA-256、字节大小、`apkUrl` 主机与文件名、`channel` 与 `prerelease` 一致。发布后资产不可变，修正只能发更高 `versionCode`。
4. 配置官方后端 `SOMNIA_APP_UPDATE_REPO=<owner>/<repo>`（必要时调整 `SOMNIA_APP_UPDATE_CACHE_TTL` / `SOMNIA_APP_UPDATE_STALE_TTL`），等待缓存过期或重启服务；分别请求 `/api/v1/app/update?channel=stable` 与 `?channel=beta`，确认不串版本。
5. 真机：在上一版本设备上触发检查，完成下载、签名校验、系统安装器和冷启动，确认版本号更新且已保存地址、登录态、本机监听数据保留。
6. 发布后观察后端日志的成功/失败分类、Gitee 下载情况与商家反馈；保留 APK 与 `update.json` 本地副本。

### 9.4 回滚与紧急停止

- 发布前发现问题：删除/替换尚未被下载的 Release，重新发更高 `versionCode`；已安装的坏版本不能远程降级，只能发修复版，必要时提高 `minVersionCode`。
- 需要立即停止新提示：关闭更新开关 `SOMNIA_APP_UPDATE_ENABLED=0`（接口返回 4040）或调整缓存；已下载未安装的包不会自动安装。
- Gitee 不可用/限流时 App 只提示重试或打开 Gitee 页面，明确不做服务器镜像兜底。

### 9.5 公开仓库只读验证说明

- 校验文件完整性：`sha256sum SomniaStation-1.3.0.apk` 与 `update.json.sha256` / `.apk.sha256` 对比。
- 校验签名：`apksigner verify --print-certs SomniaStation-1.3.0.apk`；证书 SHA-256 应与手机上已安装 App 的签名证书一致（同签名才能覆盖安装并保留数据）。
- 校验元数据：`update.json` 的 `size` 必须等于 APK 字节数（上限 20 MB），`apkUrl` 必须指向同仓库同 tag 的 `SomniaStation-{versionName}.apk`。
- 官方更新服务需要允许出站 HTTPS 访问 `gitee.com` 与 `foruda.gitee.com`；Gitee 匿名 API 实测限额约 60 次/分钟/IP，后端缓存会显著降低实际请求量。

### 9.6 实际发布记录（2026-12-11）

- 发布仓库：`https://gitee.com/xiaoheiyaya/somnia_-station/releases`（显示名 `Somnia_Station`）；已发布 `v1.3.0`、`v1.3.1`，均为正式 Release（`prerelease=false`），资产含 APK、`update.json`、SHA-256 文件。
- v1.3.0 APK SHA-256：`888328e8cbc9c0c75ea20ab440b5e25acafd63ac032a3886114f8db3d598e7f0`；v1.3.1 APK SHA-256：`6485d692cca29a8fe614b7c0486ba704aff321d74f2358f2139991fe74b5e8fb`；签名证书 SHA-256：`190da491a87fe746b46c833fb01d8cf7197f9d2c715935932b0317299a0395a7`。
- 云端 `GET /api/v1/app/update?channel=stable` 返回 v1.3.1 / versionCode 8；beta 当前返回 4040（未发布 beta）。
- **签名密钥轮换**：原 `somnia-cloud.jks` 口令不可得，维护人确认改用 `tmp_deploy_scripts/keys/somnia-release-v2.jks`（别名 `somnia-release`），口令只存用户级环境变量（`SOMNIA_ANDROID_KEYSTORE_PASSWORD` / `SOMNIA_APK_STORE_PASSWORD` / `SOMNIA_APK_KEY_PASSWORD`）。旧正式包 v1.2.1 及更早版本无法覆盖升级，所有设备须卸载后手工安装 v1.3.0（本地数据丢失）；从 v1.3.0 起同签名可自动更新。新密钥与口令须离线备份。
- 真机（Xiaomi 2410DPN6CC / Android 17）：v1.3.0(7) → 真实 Gitee 检查/下载/校验 → MIUI 系统安装器覆盖 → v1.3.1(8)，登录态保留，设置页显示 v1.3.1，手动检查“已是最新版本”。
- 联调修复：Gitee Release 列表按创建时间升序返回，后端已改为按 `created_at` 取最新；相关测试 17 passed / 13 subtests。
- 2026-12-12 补验：模拟器 API 35 + 本地 HTTPS mock 验证 SHA-256 篡改拒绝、签名不一致拒绝、Gitee 资产 404 下载失败、更新服务不可达检查失败与强制更新弹窗；手机最终卸载后重装官方 v1.3.1。已发布 v1.3.1 的 `Somnia 点餐` / `Somnia 收款通知监听` 中文标签因旧 `build_apk.ps1` 按 ANSI 读取 UTF-8 Manifest 显示为乱码（仅显示文案，不影响功能）；脚本已补 `-Encoding UTF8`，下次发版生效。
- 注意：本次工作区改动尚未推送到 Gitee `main`，Release 页面自动生成的源码 zip/tar 与 APK 源码不一致；请勿用源码归档复核 APK，应以本地工作区源码 + 已发布 APK/`update.json` 为准，推送源码后发更高版本重新归档。

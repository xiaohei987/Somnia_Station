# 安装包使用说明

`app/backend/release/` 下三个产物，按端选：

| 文件 | 大小 | 适用场景 |
| --- | --- | --- |
| `SomniaStation-Setup-0.1.0.exe` | ≈19 MB | **门店电脑（服务端）**：双击安装 → 桌面图标 → 开机自启，不装 Python |
| `SomniaStation-portable-0.1.0.zip` | ≈10 MB | **临时演示 / U 盘**：解压双击即用，不写注册表 |
| `SomniaStation-1.0.0.apk` | ≈41 KB | **店员/店长手机**：安卓安装包，装完自动找门店电脑；也可选择不装（PWA 添加到桌面） |

服务端两个包都自带完整后端（FastAPI + SQLite）与全部页面，目标机器**不需要安装 Python 或任何运行库**；APK 里是 WebView 外壳，业务逻辑仍在门店电脑上，所以**必须先装服务端**。

## 一、安装（Windows）

1. 双击 `SomniaStation-Setup-0.1.0.exe`；
2. 选择安装位置（默认 `%LOCALAPPDATA%\Programs\SomniaStation`，无需管理员权限）；
3. 勾选：桌面快捷方式（默认）、开机自动启动（门店建议勾）、放行防火墙 8000 端口（**手机要访问必须放行**，这一步需要管理员权限，失败时窗口里会给出可复制的命令）；
4. 点「开始安装」→ 完成后自动启动并打开浏览器，页面上就是本店每个桌台的二维码。

安装完成后：

| 入口 | 地址 |
| --- | --- |
| 桌台二维码总览 | `http://127.0.0.1:8000/`（电脑）· `http://<电脑IP>:8000/`（手机） |
| 顾客点餐页 | `http://<电脑IP>:8000/t/<桌台码>` |
| 商家工作台 | `http://<电脑IP>:8000/m/` |
| 接口文档 | `http://127.0.0.1:8000/api/docs` |

账号：店长 `manager / manager123`，店员 `staff / staff123`（首次启动自动写入演示门店与 6 张桌台）。

## 二、手机端安装（两种方式，任选）

### 方式 A：装 APK（推荐给店员/店长的日常使用）

1. 装好服务端并让它运行；电脑上打开 `http://127.0.0.1:8000/`；
2. 手机上**扫首页左侧那个二维码**（内容就是 `http://<电脑IP>:8000/download/SomniaStation.apk`）→ 浏览器下载 → 安装（首次会提示"未知来源"，允许即可）；
3. 打开「Somnia 点餐」：
   - **自动发现**：App 会向局域网广播问一句"门店电脑在哪"，服务端回自己的地址，自动连上；分不到就点「自动发现同一 Wi-Fi 下的门店电脑」按钮重试；
   - **手动**：填 `http://<电脑IP>:8000` → 保存并连接；
4. 登录 `manager/manager123`（店长）或 `staff/staff123`（店员）。

App 里已经处理了 WebView 的几个坑：`window.confirm`（接单/出餐的二次确认）走原生对话框、菜品图片上传走系统相册、返回键走网页历史、`usesCleartextTraffic` 允许内网 HTTP。

**门店可以用一张自定义二维码让员工免配置**：`somnia://open?base=http://192.168.1.10:8000`（App 支持这个深链，微信/相机扫码后在浏览器里点开会拉起 App）。也可以命令行直接注入：

```bash
adb shell am start -a android.intent.action.VIEW -d "somnia://open?base=http://192.168.1.10:8000"
```

### 方式 B：不装 App（PWA 添加到桌面）

顾客侧本来就无需安装：扫码即用。店员手机也可以：

- **Android（Chrome / Edge / 华为浏览器）**：打开 `http://<电脑IP>:8000/m/` → 右下角「📲 安装到桌面」；
- **iOS（Safari）**：分享 →「添加到主屏幕」；
- **微信内置浏览器**：右上角「…」→「在浏览器打开」，再按上面步骤。

Service Worker 只缓存页面壳，`/api/*` 直连，断网只是界面能打开、数据仍取最新。

> 手机与门店电脑必须在同一 Wi-Fi。二维码里的地址是**你打开的地址**：用 `127.0.0.1` 生成手机扫不开，请用局域网 IP 打开首页，或在工作台「桌台 → 二维码」里切换地址后重新生成。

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
├── static\                顾客 H5 / 商家工作台 / 图标（可自行改文案，刷新即生效）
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
| APK 装上后"连不上门店" | ① 服务端是否在运行；② 手机与电脑是否同一 Wi-Fi（公司网/酒店网可能开 AP 隔离）；③ 手动填 `http://电脑IP:8000` 试；④ 手机浏览器能打开 `http://电脑IP:8000/` 说明网络通，问题在地址填错 |
| APK 安装被拦「未知来源」 | 安卓默认策略：设置 → 安全 → 允许该浏览器/文件管理器安装未知应用；这是**自签名**安装包，不走应用商店 |
| APK 打不开相机扫码 | 本版没做扫码：门店地址用"自动发现"或手动填写；顾客扫码仍用手机自带相机 |
| 想换成 iOS 版 | iOS 需要 Mac 签名环境（开发者证书 + Xcode），当前提供 PWA 方案：Safari 添加到主屏幕，功能等同（后台提醒受 iOS 限制） |
| 安装窗口看着"没有安装按钮" | 已修复（v0.1.0 之后构建）：按钮固定在窗口底部，窗口高度按内容 + 屏幕 + DPI 缩放自适应；1366×768 的小屏会自动压缩日志区。**如果你手上的安装包是本条修复之前的，请用最新构建重装**。排查可用 `%TEMP%\somnia-installer.log` |
| 双击安装包，Windows 提示「已保护你的电脑」 | SmartScreen 对未签名程序的默认提示 →「更多信息」→「仍要运行」。正式对外分发前建议购买代码签名证书 |
| 手机打不开 `http://电脑IP:8000/` | 防火墙未放行（用管理员 PowerShell 执行安装时给出的命令），或手机与电脑不在同一网段 / 路由器开了 AP 隔离 |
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
- 签名：`app/backend/mobile/app/somnia-release.jks`（自签名，口令 `somnia123456`）；正式对外分发请换成自己的密钥库并备份

包信息：`com.somnia.station` · versionName `1.0.0` · minSdk 21（Android 5.0+）· targetSdk 34 · ≈41 KB。
SHA256：`f454fa28961e4ee086889c82270541fcadcbc4ef6478222106f91293eaf0dc9f`

## 八、APK 验证记录（Android 模拟器实测）

在 Android 11（API 30，x86_64）模拟器里安装同一份 `SomniaStation-1.0.0.apk`，逐项验证：

| 用例 | 结果 |
| --- | --- |
| 安装 + 冷启动 | ✅ `adb install` 成功，首启进入"填写门店地址"页 |
| 深链配置地址 | ✅ `somnia://open?base=http://10.0.2.2:8000` → 保存并直接打开工作台 |
| WebView 加载工作台 | ✅ 登录页 / 订单页 / 菜品页与浏览器端一致 |
| 账号登录（manager） | ✅ 进入订单列表，顶部「待处理 N」角标正确 |
| `window.confirm` 二次确认 | ✅ 弹出原生对话框「确认 / 确认接单? / 取消 · 确定」 |
| 接单写入后端 | ✅ 点「确定」后后端订单 `pending_accept → cooking`（制作中 3→4） |
| 页签切换 / 自动刷新 | ✅ 订单 ↔ 菜品切换正常，列表随轮询更新 |

截图：`app/backend/docs/screenshots/16-apk-setup.png` … `20-apk-dishes.png`。

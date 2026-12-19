# 手机使用与部署指南

目标：**门店里一台电脑跑后端，顾客和商家用手机浏览器直接用**——不装 App、不买云服务。

## 0. 一图看懂

```
门店电脑（Windows / macOS / Linux）
  └─ python run.py            ← 唯一需要常驻的进程
       ├─ 顾客扫码页  http://<电脑IP>:8000/t/<桌台码>
       ├─ 商家工作台  http://<电脑IP>:8000/m/
       └─ 接口文档    http://<电脑IP>:8000/api/docs
手机（同一 Wi-Fi）—— 相机扫码 → 点餐 → 提交；商家手机 /m/ 接单
```

## 1. 环境准备（只需一次）

1. 安装 Python 3.8 或更高版本（Windows 安装时勾选 **Add Python to PATH**）；
2. 在 `app/backend/` 目录安装依赖：

```bash
cd backend
pip install -r requirements.txt
```

> 依赖只有 3 个（fastapi / uvicorn / segno），纯 Python，无需编译器。

## 2. 启动

```bash
python run.py                 # 默认 0.0.0.0:8000
python run.py --port 8080     # 端口被占用时换一个
```

启动输出示例：

```
 电脑商家工作台：http://127.0.0.1:8000/m/
 手机商家工作台：http://192.168.1.10:8000/m/
 演示账号：      manager / manager123
```

首次启动会自动建库（`app/backend/data/somnia.db`）并写入演示门店（XX 烧烤）、6 张桌台、52 道烧烤菜（含辣度规格与售罄样例）、统一商家账号 `manager / manager123` 与隔离测试门店（`test / test123?`）。

> **顾客端页面需要先构建**（ADR-0004）：扫码入口是 `web/` 的 Flutter Web 构建，由后端同源托管。部署前执行：
>
> ```bash
> cd web && flutter build web
> python app/backend/scripts/sync_flutter_web.py   # 产物 → app/backend/static/flutter/（不入库）
> ```
>
> 构建缺失时 `/t/*` 返回引导页（提示构建步骤），接口与商家工作台不受影响。

## 3. 手机怎么连上（重点）

### 3.1 确认在同一网络
手机 Wi-Fi 与电脑必须是同一局域网（同一个路由器/同一个热点）。公司网、酒店网常开「AP 隔离」，手机连不上电脑——换成手机开热点给电脑连，或换路由器。

### 3.2 拿到电脑的局域网 IP

| 系统 | 命令 |
| --- | --- |
| Windows | `ipconfig` → 看「无线局域网适配器 WLAN」的 IPv4 地址，形如 `192.168.1.10` |
| macOS | `ipconfig getifaddr en0` |
| Linux | `hostname -I` |

也可以直接看启动日志打印的地址，或浏览器打开 `http://127.0.0.1:8000/api/v1/system/addresses` 获取候选清单。

### 3.3 放行防火墙（Windows 第一次必做）

以**管理员**身份打开 PowerShell：

```powershell
New-NetFirewallRule -DisplayName "Somnia Station 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
```

macOS / Linux 一般无需操作（若开了 ufw：`sudo ufw allow 8000/tcp`）。

### 3.4 手机验证
手机浏览器打开 `http://<电脑IP>:8000/m/`：

- 能看到商家工作台登录页→ 网络通了；
- 打不开 → 见 §8 排查表。

## 3.5 手机装 App（可选，APK）

安装包可通过 `/download/SomniaStation.apk` 下载（云端部署自 2026-12-19 起提供现行正式版 v1.3.2，versionCode 9，内置 `https://123.207.16.185`，此前是 v1.3.1 / v1.2.1；自建部署须按[安装包构建说明](install-package.md)用自己的地址与签名库重新构建并提供下载）。新版打开 App 直接进入工作台登录页，App 内没有手动填地址界面：地址按「深链传入 → 本机已保存 → 构建时默认」取值；连接失败时对话框只提供「重试」和「自动发现」，自动发现找到门店电脑后自动保存地址并重连，失败时给出网络排查提示。收款监听要求手机访问的工作台地址为可信 HTTPS，不能使用 HTTP 地址或手机自己的回环地址。

浏览器或 PWA 可使用普通商家工作台，但不能执行本机收款通知监听。
详见 [install-package.md](install-package.md)。

## 4. 顾客端体验（手机）

1. 手机扫本店任一桌台二维码（或直接访问 `/t/t-a1b2c3`）；
2. 先选**用餐方式**（堂食 / 打包自取，之后可在「餐桌号」页随时切换）→ 进入点餐页：门店名 + 桌号 + 公告 → 左分类右菜品 → 点「+」加购（带辣度等规格的菜会先弹规格面板）；
3. 底部购物车栏 → 结算 → 选人数、填备注（如「不要香菜，微辣」）→ 提交订单；
4. 订单状态页每 5 秒自动刷新：等待商家接单 → 商家正在制作 → 订单已完成；商家拒单会显示原因；
5. 想吃第二轮点「再点一些」（生成新订单，同桌合并展示在收银视角）；「呼叫服务」与订单页「结账」呼叫均有 60 秒冷却。

购物车存在手机本地：**同一桌台 30 分钟内重新进入不丢**（PRD US-W001）。

## 5. 商家端体验（手机或电脑）

1. 打开 `http://<电脑IP>:8000/m/` → 用统一商家账号 `manager / manager123` 登录（统一商家账号方案，ADR-0003 / F-M011；店员角色账号已随方案移除，旧 `staff` 凭据不可用）；
2. 「订单」页：顶部「待处理 N」红色角标 → 新单会**响铃 + 震动 + 横幅**（浏览器需允许声音；iOS 静音键打不开时点一下页面即可解锁音频）；
3. 接单 → 「制作中」；出餐 → 「出餐完成」；不能做的单 → 「拒单」并选原因（顾客端立刻看到）；
4. 「菜品」页：一键切换 上架 / 售罄 / 下架，**顾客端下一次请求即生效**；点菜品可改价、改描述、拍照上传图片；
5. 「桌台」页：每桌二维码可查看、下载 PNG（存相册/打印）和更换桌台码；顾客离店点「释放」；
6. 「统计」页：今日营收/单量/客单价/完成与取消、菜品 TOP（今日 / 近 7 天）、近 7 天营收柱状；
7. 「设置」页：门店名、公告、营业状态、默认人数和收款码。

> 用户确认本轮非真机验收以现有 Android 容器与此 H5 工作台为准；原规划的 Flutter 商家端并未实现。

### Vmq 桌台结算试点

仅供隔离环境和专用收款账号测试；真实 Android 监听设备、商家 WebView 及顾客扫码设备的完整验收尚未完成，不能用于正式商用。上游 Java 版应固定到 `f0b0f29fac51a1b600dd8c2f215ee812cf8f5905` 并单独部署，持久化备份其 H2 数据；更换默认管理凭据及通信密钥，限制 Vmq 管理接口和 `getOrder` 的网络访问，在跨设备网络上使用可信 HTTPS 代理。Somnia 的数据库和备份包含通信密钥，须限制读取权限。

1. 确保 Somnia、Vmq 和监听设备互相可达，Somnia 回调基址须可由 Vmq 访问；让监听端保持在线，并隔离其他转账以免同额误匹配。
2. 部署方按下列配置先核验并配置专用账号与二维码。商家在「设置」上传至少一种无金额收款码并保存，后续可单独更换；系统同步、回读并检查在线后自动启用。切换前的订单保留原收款归属。
3. 在「呼叫」处理结账请求；结算及异常记录保留在后端，呼叫页不显示记录入口。
4. 顾客在同一桌台会话下单并发起结账呼叫，商家在「呼叫」查看订单及应收，选择渠道发起。通用码须提醒顾客输入准确金额；仅服务端确认到账后显示结算成功。
5. 结果未知、超时或金额不一致时不得重新收费。先查询 Vmq、实际收款账户和异常记录；需要关闭时先核对并关闭 Vmq 支付单，再由商家核对到账并停用隔离该渠道的原收款账号，填写原因。退役账号不能再次使用，须配置新的隔离账号。手动确认到账也需隔离或关闭外部订单并对账。

#### Android 内置通知监听

在 Android 6.0 及以上版本安装商家 App。设备连接 Somnia 必须使用可信 HTTPS；设备令牌用 Android Keystore 加密保存，Vmq 密钥不发送到手机。商家在 Android App 的「呼叫」页通过开关自动授权当前手机，并根据系统提示授权读取通知；无需手动输入配对码。设置页可核对线索、恢复本机上传或撤销设备。仅系统监听连接且 Somnia 及 Vmq 心跳均新鲜时显示在线；锁屏、系统杀进程和厂商后台限制可能导致延迟或漏报。通知格式以当前代码中明确支持的格式为准；不认识的支付通知应人工核对，真实样本尚需验证。

用户确认监听事件、核对及审计记录暂定长期保留，不自动删除；部署方应将其纳入受保护的数据库备份，并预留存储空间。后续调整保留策略前须评估离线重传、去重和对账影响。

当前开发机 WLAN 地址为 `10.96.175.252`，App 默认构建地址为 `https://10.96.175.252:8000`；该地址只有在手机可达且部署了与 IP 匹配、手机信任的 HTTPS 证书时可用，普通 HTTP 服务不能启用监听。服务端设置 `SOMNIA_HTTPS_PORT`（如 18443）后，UDP 自动发现回复 HTTPS 地址，未设置时仍回复 HTTP 地址；监听可用的部署必须设置该变量，避免 App「自动发现」把连接改回 HTTP。部署时根据实际服务地址更新服务端 TLS、回调及网络配置，并以 `mobile/build_apk.ps1 -ServerBase https://<部署地址>:<端口>` 同步构建 App；局域网自建证书须同时用 `-TrustedCaFile` 指定 CA 并用 `-TrustedDomain` 限定生效地址。无域名的公网 IP 部署（含云上）可改用自签证书 + 构建期指纹锁定（[ADR-0007](adr/app-0007-self-signed-cert-pinning.md)）：服务器以 nginx 443 反代现有 HTTP 后端（参考部署侧 `enable_https.sh`，执行后打印构建参数），构建时用 `-CertSha256 <叶证书SHA-256>`（云构建脚本对应 `SOMNIA_APK_CERT_SHA256`）烘焙锁定指纹——锁定仅对烘焙的 ServerBase 生效，指纹不匹配或未烘焙时仍走系统默认校验。更换部署地址不依赖商家输入，App 内已无手动填地址入口，旧安装通过重新构建 APK、`somnia://` 深链或连接失败后的「自动发现」切换到新地址，更换地址或端口后须重新登录。手机上的 `127.0.0.1` 指手机自身，不是电脑。Somnia 到 Vmq 的地址由 `SOMNIA_VMQ_BASE_URL` 单独配置。

仅测试连接而不启用收款码时，后端可单独设置 `SOMNIA_VMQ_STORE_ID`、`SOMNIA_VMQ_BASE_URL`、`SOMNIA_VMQ_SECRET`。这只允许授权设备转发心跳，不能绕过其余部署配置和收款码核验，也不会启用收款渠道。Vmq 仍为独立部署的固定版本 Java 进程，建议仅在本机回环或受保护网络提供服务。

本机临时真机测试使用仅对本 App 及指定热点地址信任的本地测试证书；热点地址变化、证书到期或电脑重启后需要重新配置或启动相关服务。`start_emulator.ps1` 的模拟器本地构建通过 adb 反向端口转发连接 `https://127.0.0.1:18443`，并内嵌 `data/local-tls/ca.pem` 信任，需先由 `start_backend.bat`（`data/start_payment_stack.py`）启动 TLS 终结代理。正式部署应使用手机可信的 HTTPS 证书和可达的稳定地址；不得信任来自客户端的伪造转发头。

#### 部署配置和同步恢复

在启动 Somnia 的受保护服务环境中设置以下环境变量（不要写入仓库、日志、截图或公开脚本）：`SOMNIA_VMQ_STORE_ID`、`SOMNIA_VMQ_BASE_URL`、`SOMNIA_VMQ_CALLBACK_BASE_URL`、`SOMNIA_VMQ_ACCOUNT_ID`、`SOMNIA_VMQ_SECRET`、`SOMNIA_VMQ_ADMIN_USER`、`SOMNIA_VMQ_ADMIN_PASSWORD`、`SOMNIA_VMQ_WECHAT_SHA256`、`SOMNIA_VMQ_ALIPAY_SHA256`。当前部署支持一个指定门店；Vmq 应专用于该门店。数据库及备份也包含通信密钥，须限制权限。

部署方必须通过可信渠道亲自确认拟启用收款应用的真实账号，核验二维码无预设金额，并从可信解码结果的 UTF-8 内容计算小写 SHA-256 填入对应变量（例如在受保护的 Python 环境使用 `hashlib.sha256(code.encode("utf-8")).hexdigest()`，不要将二维码内容写入命令历史或日志）。仅启用微信时可不配置支付宝摘要，反之亦然；至少配置一个渠道摘要。已配置的摘要必须对应该门店同一稳定账号标识；更换码时先确认仍属于原账号并更新对应摘要，再让商家上传。不要把新标识赋给原账号以绕过隔离或退役。系统只能比对已核准摘要，不能自行证明线下账号身份或无金额。升级后，缺失部署配置或摘要不匹配时既有验证标志不能用于新建结算或展示旧支付码，但原支付单及其金额占用会保留供核对。既有服务地址、回调地址、密钥或账号与部署配置不一致时会拒绝保存；须先停用服务并由部署方审查旧订单、回调、退役记录，制定安全迁移方案，不能直接改库绕过限制。

同步写入结果或回读未知、进程中途退出时，两个渠道保持未验证并留 `vmq_configuration_guard` 锁。部署方先停止 Somnia 和 Vmq、确认无在途管理请求，备份数据库，核对 Vmq 实际配置、两个收款账户、收款码以及所有待处理支付；不能假设远端已回滚。确认安全后由部署方删除该门店的 guard 行（保留所有结算、占用、退役及审计记录），启动服务并让商家重新保存、完成回读和在线验证。校验失败或监听离线也不会启用渠道；按提示修复后重新保存。存在金额占用时须先按原流程核对并处理，绝不能直接清除占用。

发现意外转账时，商家应对照 Vmq 订单、实际收款记录和桌台结算，记录差异及处理结果；若可能重复收费，先停止再次收费，再按实际到账情况线下处理。系统无法识别与有效结算同渠道、同金额的意外转账，可能不会生成异常提示，也不会自动撤销已确认的收款记录。

本项目无法验证真实账户是否已停用或证明实际到账；商家必须在收款应用和账户侧完成核实。回调验签及 Vmq 状态不能替代银行凭证。详细状态和接口见 [桌台结算接口](spec/api/backend-checkout.md)。

## 6. 二维码生成与打印

- 二维码地址优先使用 `SOMNIA_PUBLIC_BASE_URL`，否则使用访问时的 Host。用 `127.0.0.1` 打开工作台生成的码手机无法访问，请使用手机可访问的局域网地址或配置公开地址。本地 TLS 终结代理（`data/local-tls/proxy.py`）会把手机请求的 Host 以 `X-Forwarded-Host` 转给后端，手机经代理打开工作台时生成的码即代理地址本身。
- 云部署（见 §10.1）已把 `SOMNIA_PUBLIC_BASE_URL` 固定为 `https://123.207.16.185`：二维码内容不再随访问地址变化，直接从工作台重新下载打印即可；换服务器/换证书方案时需重新打印。
- 商家工作台「桌台 → 二维码」可查看、下载和更换桌台码，以及打开点餐页。
- 打印建议：`qrcode.png?scale=12` 约 396×396 px，贴到桌面时按 **4cm × 4cm** 以上打印，四周留白别裁掉（二维码需要静区）。
- 换 Wi-Fi、换电脑、上公网都要**重新生成**二维码并重新打印；旧码内容不会自动跟随 IP 变化。

## 7. 数据、备份与重置

| 操作 | 做法 |
| --- | --- |
| 备份 | 停服后复制 `app/backend/data/somnia.db`（WAL 模式请连 `-wal`、`-shm` 一起复制；或热备 `sqlite3 data/somnia.db ".backup data/backup-YYYYMMDD.db"`） |
| 恢复 | 停服 → 覆盖 `data/somnia.db`（并删除 `-wal/-shm`）→ 启动 |
| 重置演示数据 | 停服 → 删除 `data/somnia.db*` → 启动（会重新 seed） |
| 改端口/时区/会话时长 | 环境变量：`SOMNIA_PORT`、`SOMNIA_TZ_OFFSET_MINUTES`（默认 480）、`SOMNIA_TABLE_TTL_HOURS`、`SOMNIA_MERCHANT_TTL_HOURS` |
| 固定二维码地址 | 环境变量 `SOMNIA_PUBLIC_BASE_URL=http://192.168.1.10:8000`，之后不管从哪个地址访问，二维码都写这个地址 |

## 8. 开机自启（门店主机常驻）

**Windows（计划任务）**：

```powershell
schtasks /create /tn "SomniaStation" /tr "\"C:\Python38\python.exe\" \"D:\点单系统\...\backend\run.py\"" /sc onstart /ru SYSTEM /rl HIGHEST
```

更省事的做法：用 [NSSM](https://nssm.cc/) 注册成 Windows 服务（`nssm install SomniaStation <python.exe> <run.py 绝对路径>`），崩了自动拉起。

**macOS/Linux**：用 `systemd` 或 `pm2`/`supervisord` 守护，`WorkingDirectory` 指向 `app/backend/`。

## 9. 常见故障排查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 手机上打不开 `http://IP:8000/m/` | 防火墙未放行 / 不在同一网段 / AP 隔离 | 按 §3.3 加规则；`ping IP` 先通；换热点 |
| 扫码后提示「桌台码无效」 | 二维码是旧码（桌台码被重新生成/桌台删除） | 商家工作台重新生成并重新贴 |
| 扫码打开是 `127.0.0.1` 页面打不开 | 二维码用本机地址生成 | 用手机可访问的局域网地址打开商家工作台重新获取二维码，或配置 `SOMNIA_PUBLIC_BASE_URL` |
| 新订单没有铃声 | 浏览器禁止自动播放；iOS 静音键 | 先手动点一下页面；关静音；允许站点声音 |
| 提示「会话已过期」 | 桌台会话 4 小时到期 | 重新扫码（购物车仍在本地，30 分钟内可恢复） |
| 提示「门店当前未营业」 | 营业时间之外下单 | 设置页改营业时间，或跨零点写成 `17:00`–`02:00` |
| 图片上传失败 | 超过 5MB 或格式不支持 | 压缩到 5MB 内，仅 jpg/png/webp/gif |
| 端口被占用 | 已有一个实例在跑 | `python run.py --port 8080`，注意二维码地址随之改变 |
| 数据看起来"回到初始" | 误删了 `data/` 或用错工作目录 | 检查启动目录，用备份恢复 |

## 10. 公网/远程访问（M2 再考虑）

- 门店内网用 HTTP 即可；**一旦暴露到公网必须 HTTPS**（PRD §7 安全要求），否则顾客会话 token 明文传输；
- 最简做法：Nginx 反代 `127.0.0.1:8000` + 免费证书（Let's Encrypt / 云厂商），并把 `SOMNIA_PUBLIC_BASE_URL` 设为公网域名；
- 没有公网 IP 时可用 frp / Cloudflare Tunnel 内网穿透；穿透域名同样要配证书；
- 公网部署前把 CORS 白名单收紧（当前为便于联调放开 `*`），并考虑给 `/api/v1/sessions` 加频控。

### 10.1 云部署现状（2026-12-10 已实施：HTTPS + 纯 IP 证书）

后端已部署到腾讯云服务器 `123.207.16.185` 并启用受信任 HTTPS，顾客扫码不再出现「安全风险」警告（2026-12-10 由原服务器迁移至本机）：

- **服务地址**：`https://123.207.16.185` —— 顾客扫码页 `/t/<桌台码>`、商家工作台 `https://123.207.16.185/m/`、接口文档 `/api/docs`；
- **证书**：Let's Encrypt **纯 IP 短效证书**（`shortlived` profile，约 6 天有效）。服务器自带的 certbot 经系统定时器 `snap.certbot.renew.timer` 每天两次自动续期，续期后 deploy hook 发布证书并重启 somnia——**无需域名、无需注册任何账号**；HTTP-01 验证仅在续期瞬间占用 80 端口，常态下 80 无服务；
- **为什么不用免费域名**：大陆服务器上未备案域名访问 80/443 会被云厂商拦截（实测 302 到未备案提示页）；免注册域名（nip.io/sslip.io）不在公共后缀清单，Let's Encrypt 对其签发限额全球共享，基本签不出证书。纯 IP 证书绕开这两个问题；
- **旧地址失效**：此前云服务器的地址（含 80 端口的 HTTP 入口）不再使用，二维码与书签需按新地址重新生成打印；
- **商家 App**：已按新地址重建为 **v1.2.1（versionCode 6）**——内置默认地址 `https://123.207.16.185`，不烘焙证书指纹（新服务器证书公开可信且每次续期都会更换，走系统默认校验），用手机上已有的签名钥匙原位覆盖安装，App 数据（已保存地址、登录态、本机监听数据）保留。构建用 `mobile/build_apk.ps1 -ServerBase https://123.207.16.185` 或云构建脚本（`SOMNIA_APK_SERVER_BASE`）；下载入口 `/download/SomniaStation.apk` 当时已换成这个包（文件名沿用 `SomniaStation-1.0.0.apk`）；2026-12-16 同步为 v1.3.1（versionCode 8，带应用内更新），2026-12-19 已同步为现行正式版 v1.3.2（versionCode 9，补齐 `VIBRATE` 权限并修复中文应用标签），核对记录见[安装包文档](install-package.md) §9.6 和[测试文档 004](test/004-后端与顾客端自动化测试清单.md) §2.4 的巡检脚本（`server_inspect.py` 安装包项）。安装包使用部署方保管的签名库，更换签名库会导致无法覆盖安装；指向原服务器的构建不再可用；
- **桌台结算（Vmq）**：固定版本 Vmq 已部署（systemd 单元 `somnia-vmq`，仅监听 127.0.0.1:18080，JVM 内存硬上限 480M，全新 H2 数据），后端经 `/opt/somnia/vmq/vmq.env` 接入并沿用原服务器已核验的微信收款码摘要。**收款渠道尚未启用**，需要 ① 商家在手机上核对后点「已核对，恢复上传」，清除本机「上传已暂停」状态并重新配对监听；② 监听在线时在「设置」上传真实收款码并保存。在此之前监听显示「未开启」、收款码显示「未验证」，桌台结算抽屉只能预览，不能发起收款；
- **服务形态**：安装目录 `/opt/somnia`（`venv`、`app/backend`、`tls`），systemd 单元 `somnia.service` 以非 root 用户 `somnia` 运行，uvicorn 直接监听 443；运行数据在 `/opt/somnia/app/backend/data`，本次为全新部署（演示数据），未迁移原服务器数据；Vmq 在 `/opt/somnia/vmq`（凭据 `credentials.json` 与接入配置 `vmq.env` 仅 root 可读，数据目录归 `somnia-vmq`），同样为全新数据；
- **部署脚本**：本机执行 `bash tmp_deploy_scripts/deploy.sh`（打包当前工作区后端 → 上传 → 安装 → 重启自检；首次部署或重新签发证书加 `--tls`），日常远程操作用 `tmp_deploy_scripts/remote.sh`；服务器端 `deploy_server.sh` / `enable_tls.sh` 幂等可重跑（签发失败自动恢复 HTTP），systemd 单元由它们生成（快照 `somnia.service`）。Vmq 接入用 `deploy_vmq.sh`（先上传 WAR 与可选的 `code_digests.json`，幂等）；安装包发布用 `publish_apk.sh`（把 `app/backend/static/download/` 里的包同步到下载入口并校验，不重启服务）；单元快照另有 `somnia-vmq.service`。服务器只读巡检用 `python app/backend/tests/server_inspect.py`（在 Git Bash 下执行：本机做外网探测，再经 `remote.sh` 把只读命令传到服务器执行，不在服务器上留文件；加 `--dry-run` 才做续期演练），逐项对应见[测试文档 004](test/004-后端与顾客端自动化测试清单.md)；`enable_https.sh`（自签证书 + nginx）为备选方案；`swap_cert_10y.sh` / `restore_le_cert.sh` 及原服务器的密码登录辅助脚本已作废、仅留档；
- **真机验证（2026-12-10，小米 2410DPN6CC / Android 17，App v1.2.1）**：冷启动直连新服务器、退出后重新登录、手机浏览器打开桌台码下单 → App 收到待接单提醒 → 接单 / 出餐完成（原生二次确认）、服务呼叫与结账呼叫的接收与标记已处理、桌台码（解码为 `https://123.207.16.185/t/<桌台码>`）、桌台结算预览抽屉、菜品与统计页均通过。未完成：收款监听配对、真实收款码核验、真实支付通知与到账（见上文「桌台结算（Vmq）」，需商家本人操作）。
- **已部署的修复（2026-12-19，随 v1.3.2 发布）**：① 顾客菜单页滚到底后，最后一张菜品的「+」被呼叫服务悬浮球遮挡；② 从「订单」页签进入订单状态页后点「再点一些」回不了主页点单页签；③ 菜单页呼叫服务后，「餐桌号」页的呼叫按钮整段冷却显示「呼叫冷却中（0 s）」；④ 浏览器版商家页的测试员身份行重复显示「测试员 · 测试员 · 测试环境」。2026-12-19 已用 `deploy.sh` 部署后端、商家 H5（`app.js` v68、`sw.js` 缓存 `somnia-v69`，含 Android 专用布局 `android.css` / `android.js`）与最新顾客端 Flutter 构建，并同步 `/download/SomniaStation.apk` 为 v1.3.2；线上静态资源与哈希核对通过（`android.css` / `android.js` 200，`main.dart.js` 与本地构建一致）。部署后在手机或电脑浏览器上复验：菜单滚到底，点最后一个分类最后一道菜的「+」能加购；在「订单」页签点卡片进状态页再点「再点一些」，回到菜单且底栏选中「主页」；菜单页点「呼叫服务」后切到「餐桌号」页，按钮显示剩余秒数；测试员登录后身份行是「测试员 · 测试环境」。详见[测试文档 004](test/004-后端与顾客端自动化测试清单.md) §6 的 BUG-04～BUG-07。

### 10.2 商家 App 更新服务（v1.3.0 起）

- **官方更新服务**：App 固定访问 `https://123.207.16.185/api/v1/app/update?channel=stable|beta`，不跟随门店当前连接的服务器；门店自建/离线服务器上的 App 仍会向官方服务检查更新（[F-M015](spec/features/app/f-m015-app-update.md)）。接口公开只读，不返回任何密钥。
- **云端出站要求**：官方更新服务所在服务器必须允许出站 HTTPS 访问 `gitee.com` 与 `foruda.gitee.com`（API 与资产重定向）。若出口有代理/防火墙，需放行这两处 443；后端只走直连 `http.client`，不读取系统代理环境变量。
- **后端配置**：公开 Release 仓库用 `SOMNIA_APP_UPDATE_REPO=<owner>/<repo>` 指定（默认 `xiaoheiyaya/somnia_-station`）；`SOMNIA_APP_UPDATE_CACHE_TTL` 默认 300 秒、`SOMNIA_APP_UPDATE_STALE_TTL` 默认 86400 秒；紧急停止提示设 `SOMNIA_APP_UPDATE_ENABLED=0`（接口返回 4040）。公开仓库不需要 token，也不要在服务器或 App 中保存 Gitee token。
- **IP/证书变更影响**：App 的官方更新服务地址是构建期固定值。**服务器 IP 变更后，旧版 App 将无法再查到更新**，必须先保持 IP 稳定，或发布通知让商家手动安装指向新地址的 APK；Let's Encrypt 短效证书续期不影响已安装 App（走系统默认校验），但域名/证书链变更需重新评估。若继续使用纯 IP，应把 IP 变更纳入发布运维。
- **首次上线**：v1.3.0（versionCode 7）必须手动安装到现有设备；从 v1.3.1 起才能验证自动检查、下载、覆盖安装与数据保留。beta 测试包使用相同包名/签名，`versionCode` 必须高于当前 stable；从 beta 回 stable 时若 stable 版本号更低，需要卸载重装并会丢失 App 本机数据。
- **实际发布与密钥轮换（2026-12-11）**：`v1.3.0`、`v1.3.1` 已发布到 `https://gitee.com/xiaoheiyaya/somnia_-station/releases`，云端接口返回 v1.3.1/8，真机覆盖升级、登录态保留和“已是最新版本”检查通过。因原 `somnia-cloud.jks` 口令不可得，维护人确认改用新密钥 `tmp_deploy_scripts/keys/somnia-release-v2.jks`（别名 `somnia-release`，口令只存用户级环境变量）。**已安装 v1.2.1 及更早版本的设备签名不一致，无法覆盖更新，必须卸载后手工安装 v1.3.0，本地地址/登录态/监听数据会丢失**；从 v1.3.0 起同一新密钥可自动更新。新密钥与口令须离线备份。
- **v1.3.2 发布（2026-12-19）**：已发布正式 Release `v1.3.2`（versionCode 9，minVersionCode 6），云端 `stable` 接口返回 v1.3.2/9（`beta` 为 4040），`/download/SomniaStation.apk` 已同步为同包；源码先提交并推送到 `main` 再建 tag，Release 源码归档与 APK 对齐。核对与部署细节见 [install-package.md](install-package.md) §9.6。
- **发布与验证**：构建参数、`update.json` 生成、Gitee Release 检查表和只读验证说明见 [install-package.md](install-package.md) §九；后端接口契约见 [backend-app-update.md](spec/api/backend-app-update.md)。

### 10.3 生产服务器运维手工步骤（需用户授权）

需要授权、没有自动化的运维操作步骤（原[测试文档 003](test/003-服务器运维与部署测试.md) 的 Y-14、Y-16、Y-17 等，2026-12-19 从测试文档移到本节）。动服务器前必须取得用户授权、定好时间窗口；工具都在本机 `tmp_deploy_scripts/`（不入库），远程操作经 `remote.sh`。服务器只读巡检用 `python app/backend/tests/server_inspect.py`（见[测试文档 004](test/004-后端与顾客端自动化测试清单.md) §2.4），不需要授权；下面的步骤不在巡检脚本里。

**备份约定**

- 主库 `somnia.db` 是 WAL 模式，最近的写入在 `-wal` 里；**只拷贝 `somnia.db` 会丢掉最近的写入**。服务器没有 `sqlite3` 命令行，必须用 venv 里 Python 的 `sqlite3.Connection.backup` 做在线备份（下面的命令）。
- 备份放在 `/var/backups/somnia/`（700 root，备份文件 600 root），在数据目录之外，仅 root 可读。
- 每次执行需授权的运维操作之前，先做一份当次备份（至少包含数据库、上传图片、`/opt/somnia/tls`、两个单元文件）；恢复演练和服务器重启还要先记下同机其他服务的状态：`docker ps`、`systemctl list-units --state=running`、`sudo ss -tlnpH`。
- 2026-12-16 的手工备份仍在服务器 `/var/backups/somnia/`（仅覆盖当时的手工操作，不是定时备份；定时备份和续期失败告警在[计划 019](plan/019-运维缺口修复.md) 跟踪）。
- 2026-12-19 起 `tmp_deploy_scripts/deploy.sh` 在发布前自动执行当次备份并另存上一版代码包（备份失败即中止发布），本次 v1.3.2 发布已实际走通；下面的手工命令保留用于未自动覆盖的场景。

**当次在线备份（原 Y-16，需授权）**

① 在服务器上建目录：`sudo mkdir -p -m 700 /var/backups/somnia`。

② 服务不停，用 venv 的 Python 做在线备份（在服务器上执行）：

```bash
sudo /opt/somnia/venv/bin/python - <<'PY'
import sqlite3, time
name = time.strftime('/var/backups/somnia/somnia-%Y%m%d-%H%M.db')
src = sqlite3.connect('file:/opt/somnia/app/backend/data/somnia.db?mode=ro', uri=True)
dst = sqlite3.connect(name)
src.backup(dst)  # 在线备份，WAL 里的写入一并带走
print('integrity:', dst.execute('PRAGMA integrity_check').fetchone()[0])
print('orders:', dst.execute('SELECT count(*) FROM orders').fetchone()[0])
dst.close(); src.close()
PY
```

③ 打包上传图片、证书与单元文件（仅 root 可读）：

```bash
sudo tar czf /var/backups/somnia/uploads-<时间>.tar.gz -C /opt/somnia/app/backend/data uploads
sudo tar czf /var/backups/somnia/tls-<时间>.tar.gz -C /opt/somnia/tls .
sudo tar czf /var/backups/somnia/units-<时间>.tar.gz -C /etc/systemd/system somnia.service somnia-vmq.service
```

④ 校验：`sudo ls -la /var/backups/somnia`（目录 700 root、文件 600 root）；备份库 `PRAGMA integrity_check` 为 `ok`，订单、桌台计数与线上库一致；`tar tzf` 能列出各包文件。

**恢复演练（原 Y-17，需授权）**

前提：选没有营业的时段；先按上面做一份当次备份 A；商家端已登录；备份 A 之后造一条可辨认的测试数据（例如下一单测试订单）。

① `sudo systemctl stop somnia`。

② `sudo mkdir -m 700 /var/backups/somnia/drill`，把 `somnia.db`、`somnia.db-wal`、`somnia.db-shm` 移进去保留（可放回）。

③ `sudo install -o somnia -g somnia -m 640 /var/backups/somnia/<备份A>.db /opt/somnia/app/backend/data/somnia.db`，不恢复 `-wal`、`-shm`；需要时解开 uploads 包。

④ `sudo systemctl start somnia`。

⑤ 核对：订单数回到备份 A 的时点，之后造的测试订单消失；商家端不重新登录可用；健康检查、顾客页、商家页、更新接口按 §10.1 的核对项通过。

回退：停服，把 ② 保留的三个文件放回 `data/`、属主 `somnia`，启动服务；确认健康检查 200、数据回到演练前。

**回滚上一版代码（原 Y-14，需授权）**

前提：保留了上一版代码包（`deploy.sh` 发布前已自动在服务器 `/var/backups/somnia/` 生成 `backend-code-<stamp>.tar.gz` 并另存本机 `tmp_deploy_scripts/backups/somnia-backend-<stamp>.tar.gz`；手工发布时把本机 `tmp_deploy_scripts/somnia-backend.tar.gz` 另存成带日期的文件名）和发布前的数据库备份。

① 触发条件：发布后健康检查失败，或冒烟发现新版有问题。

② 代码回滚：将上一版包上传到 `/tmp/somnia-backend.tar.gz`（服务器侧可用 `/var/backups/somnia/backend-code-<stamp>.tar.gz`），在服务器上按 `deploy_server.sh` 重装（`sudo -n bash /tmp/deploy_server.sh`，与 `deploy.sh` 的安装步骤相同）。

③ 新版改过数据库结构、旧版读不了时：停服后按上面「恢复演练」的 ③ 用发布前的备份恢复数据库。

④ 健康检查和业务冒烟。

回滚后仍不正常：保留现场（`journalctl -u somnia -n 200`），恢复最初的备份，通知用户。

**续期后的取证（原 Y-7 的被动观察部分，只读）**

一次自动续期之后（定时器在 `snap.certbot.renew.timer`，每天两次）查：`journalctl -u somnia --since "<续期时间>" --no-pager` 看停止、启动记录和中断时长；`journalctl -u snap.certbot.renew.service --since "<续期时间>" --no-pager` 和 `sudo grep -l ERROR /var/log/letsencrypt/letsencrypt.log*`；`sudo ss -tlnpH` 确认 80 端口已释放；同机其他服务的端口抽查。2026-12-14 那次续期重启中断约 35 秒（[测试文档 003](test/003-服务器运维与部署测试.md) BUG-07）。手动触发续期有签发限额，只在自动续期失败、需要补证时用，须用户授权：`sudo certbot renew --cert-name 123.207.16.185`。

## 11. 手机兼容性核对清单

- [x] iOS Safari（iPhone 12 / iOS 16+ 实测流程通过）
- [x] Chrome（Android）与微信内置浏览器（X5/Chromium）—— 页面未使用 `?.`、`??` 等新语法，`fetch`/`closest`/CSS `env(safe-area-inset-*)` 均已覆盖
- [x] 竖屏 375–430pt 无横向滚动；刘海屏安全区已适配
- [ ] 微信内「分享/长按识别二维码」专项回归（上线前补）
- [ ] iOS 低电量模式下的音频提醒（静音键/勿扰会拦截，属系统限制）


## 商家登录会话与升级

升级和重启须保留 `SOMNIA_DATA_DIR`（数据库及 `secret.key`）及同一访问地址、端口。更换域名、端口或清理浏览器/WebView 数据后需要重新登录；浏览器不能跨来源迁移凭据。建议通过可信 HTTPS 访问，避免明文网络泄露凭据。排查时记录端类型、来源是否变化、登录至失效间隔、重启升级时间、服务端错误分类及数据目录持久性，不记录密码、token 或授权头。

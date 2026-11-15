# 收款通知监听接口（试点）

设备接口、自动授权接口与旧配对码生成接口必须经可信 HTTPS；部署在 TLS 反向代理后时，后端只能信任代理实际来源设置的协议，不得信任来自公网的任意转发头。接口均在 `/api/v1` 下。设备凭据仅通过 Authorization Bearer 发送，仅保存其 SHA-256 摘要；配对码为一次性高熵随机值，五分钟有效，不写入 URL 和日志。测试门店禁止配对及真实收款。

| 方法与路径 | 权限 | 用途 |
| --- | --- | --- |
| POST `/merchant/payment-listener/authorize` | 商家，HTTPS | 为当前手机签发 `deviceToken` 和 `deviceId`；原设备立即失效，保留事件并记录审计。测试门店禁止调用。 |
| POST `/merchant/payment-listener/pair-code` | 商家，HTTPS | 旧客户端兼容：生成一次性配对码，替换尚未使用的旧码。 |
| POST `/payment-listener/pair` | 配对码，HTTPS | 旧客户端兼容：`{code}` 交换设备凭据；新设备替换原设备，并记录操作人。 |
| POST `/merchant/payment-listener/revoke` | 商家 | 撤销设备及未使用的配对码，保留事件和结算记录。 |
| POST `/payment-listener/heartbeat` | 设备，HTTPS | 通知监听服务连接时调用，`{needsReview: bool}` 表明手机是否需要人工核对，并由后端转发至 Vmq。设备和本设备转发成功的 Vmq 心跳各须在 90 秒内。 |
| POST `/payment-listener/disconnect` | 设备，HTTPS | 正常断开时主动标记离线；系统杀进程时以心跳超时为准。 |
| POST `/payment-listener/events` | 设备，HTTPS | `{eventId,channel,amountCents}`，事件 ID 为 32 位小写十六进制，金额正整数分；仅核验后的渠道可发送。持久化后同 ID 可重传，内容不一致拒绝。 |
| GET `/merchant/payment-listener/status` | 商家 | 返回 `unpaired`、`offline`、`vmq_unavailable`、`review`、`online` 或 `test_store`；有设备时返回 `deviceId`，供 App 检查是否为本机。 |
| GET `/merchant/payment-listener/events` | 商家 | 最近 100 条线索及核对结果；不返回原始通知。 |
| POST `/merchant/payment-listener/events/{eventId}/resolve` | 商家 | `{deviceId,reason}`，记录人工核对结果，不改变付款或释放金额。 |

同一活动通知发生更新时无法可靠判定是否为新到账，手机暂停自动上传并提示人工核对；用户确认后恢复。后端先提交 `sending` 状态和单调递增的 Vmq 发送时间戳再发送 Vmq，避免同毫秒不同事件被上游当作重复；发送失败、超时或重启中断转 `review`，不自动重发。`received` 表示确认尚未开始上游发送，可由同 ID 重传领取；人工核对后的线索不得重新投递。设备与 Vmq 的心跳、接收成功或上游应答均不等于实际到账。用户于 2026-11-06 确认事件、核对与审计记录暂定长期保留、不自动删除；保存范围限事件 ID、渠道、金额、状态、必要时间和操作审计。以后调整须先评估离线重传、去重与对账影响。

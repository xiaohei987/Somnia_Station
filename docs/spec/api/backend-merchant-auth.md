# 商家认证与续期

登录 `POST /api/v1/auth/merchant/login` 请求 `username`、`password`，返回 `accessToken`、`expiresIn`（秒）、`refreshToken`、`idleExpiresAt`、`absoluteExpiresAt`（Unix 秒）和 `user`。默认 access 12 小时、闲置 30 天、绝对期限 90 天，分别由 `SOMNIA_MERCHANT_TTL_HOURS`、`SOMNIA_MERCHANT_IDLE_DAYS`、`SOMNIA_MERCHANT_ABSOLUTE_DAYS` 配置。

`user` 形如 `{ id, username, displayName, role, isTester, store: { id, name } }`；`role` 为遗留兼容字段，恒为 `manager`（统一商家账号，[ADR-0003](../../adr/app-0003-unified-merchant-tester.md)），新代码不得依赖。密码错误或账号停用返回 `4010`。

```json
{
  "accessToken": "eyJzdWIiOiJzdDAwMSIs...",
  "expiresIn": 43200,
  "user": { "id": "st0001", "username": "manager", "displayName": "演示商家", "role": "manager", "store": { "id": "s01", "name": "XX 烧烤" } }
}
```

`user.isTester` 标记测试门店身份；当前测试员使用 `manager` 权限，并受测试门店真实收款限制。首次启动初始化 `test / test123?` 及独立测试门店，已有数据库也适用；同名账号或测试门店 ID 已被其他数据占用时不会覆盖，服务端日志提示。重复启动保留账号和测试数据。

续期 `POST /api/v1/auth/merchant/refresh` 请求体 `{refreshToken, requestId}`；requestId 是客户端生成的随机操作标识，必须在网络重试时保留。成功返回新 access、refresh 和期限；下一次轮换须使用新的 requestId。为恢复响应丢失，同一旧凭据和同一 requestId 仅可重放最近一次续期，返回相同新续期凭据；其他旧凭据请求拒绝。客户端须持久化请求标识直到结果保存，协调同源标签页；凭据禁止进入 URL 或日志。

受保护接口保留 `4010`。`data.reason` 为 `access_expired` 时可续期；`session_expired` 为闲置或绝对期限到达，`session_revoked` 为会话已撤销，`refresh_invalid` 为续期凭据无效，`session_invalid` 为会话不存在，`account_disabled` 为账号停用。其他网络及服务错误不表示登录失效。登录密码错误独立处理。仅安全读取可在续期后自动重试，写操作需确认结果。

`POST /api/v1/auth/merchant/logout` 使用当前 access token。新客户端可使用 `POST /api/v1/auth/merchant/logout-session` 请求体 `{refreshToken, requestId}`；轮换中使用原请求标识，即使 access 已过期或响应尚未送达也能撤销当前会话。两者不影响其他设备，`serverRevoked` 表示是否找到并撤销；离线时客户端立即清理本机并提示结果未知。旧版无会话 token 在原有效期内继续有效，但无法服务端撤销或续期。

服务端仅保存续期凭据摘要；重放恢复依赖持久签名密钥。H5 将会话保存在 localStorage，并使用 IndexedDB 持久化最近一次轮换记录以恢复进程中断；退出会删除这些记录。同源脚本可访问这两种存储，须控制 XSS，使用 HTTPS 才能保护凭据在传输中不被窃听，HTTP 局域网访问存在明文风险。WebView 启用 DOM 存储且禁止混合内容，不再自动切换已保存的服务地址；地址变化无法迁移登录态。

兼容限制：旧客户端的二维码和 SSE 读接口仍可能使用 URL 查询参数传 access token，不能保证旧客户端 URL 不含凭据。应用自身 access log 不记录查询字符串；部署在反向代理前时也必须关闭或脱敏代理查询日志，代理及浏览器历史仍可能暴露旧版 URL。新客户端必须使用 Authorization header，不得在 URL 或日志写入凭据。

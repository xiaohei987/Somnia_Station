# 测试工作台接口

商家认证后，服务端按账号绑定的隔离测试门店授权（测试员账号，即 `store_id` 等于测试门店的商家）；普通门店商家返回 `4030`。接口不接受调用方指定门店，也不连接真实收款或监听设备。

- `POST /merchant/test-tools/operations`：`{requestId, action, params?}`。`requestId` 为 8～100 位字母、数字、下划线或连字符；`action` 为 `examples`（生成示例分类、菜品、桌台）、`orders`（生成测试订单）、`call`（生成待处理呼叫）或 `reset`（重置测试门店业务数据并恢复示例）。`params` 为可选对象，字段按动作生效，填错类型或越界返回 `4000`；省略 `params` 或字段时行为与一键固定生成一致：

  - `examples`：`dishName`（≤60 字，缺省「测试菜品」）、`dishPriceCents`（0～10000000 整数分，缺省 1200）、`dishCategory`（≤60 字；测试门店存在同名分类则加入，否则新建，缺省新建「测试分类」）、`dishOnSale`（缺省在售，`false` 生成下架菜品）、`dishCount` 与 `tableCount`（1～20，缺省 1；多于 1 时名称自动追加序号）、`tableName`（≤60 字，缺省「测试桌+随机后缀」，多张时作为名称前缀）、`tableSeats`（1～50，缺省 4）。返回 `{message, dishCount, tableCount}`。
  - `orders`：`tableId`（须为测试门店桌台，缺省取第一张可用桌）、`items`（≤20 项 `{dishId, quantity?, priceCents?}`；`dishId` 须为测试门店菜品且不得重复，`quantity` 1～99 缺省 1，`priceCents` 0～10000000 整数分，缺省使用菜单价，用于构造快照金额与菜单价不一致；缺省 items 取第一道在售菜品数量 1）、`statuses`（≤4 项 `{status: pending_accept|cooking|completed|cancelled, count: 1～20}`，同一状态不得重复，缺省四种各 1 笔）、`note`（≤200 字，缺省「测试订单」）。订单金额为各菜品单价×数量之和。返回 `{message, orderCount}`。
  - `call`：`kind`（`service`|`bill`|`water`，缺省 `service`）、`note`（≤200 字，缺省「测试呼叫」）、`callCount`（1～20，缺省 1）。返回 `{message, callCount}`。
  - `reset`：不使用 `params`。

  订单和呼叫生成依赖可用测试桌台与菜品（示例数据缺失时返回 `1006`「请先生成示例菜品和桌台」）；`orders` 显式指定的桌台或菜品不存在于测试门店时返回 `4040`。
- `GET /merchant/test-tools/operations/{requestId}`：查询已提交操作的 `{action, result}`；未找到返回 `4040`。客户端在响应丢失时使用原编号查询或重试，不得另造编号重复提交。

操作与结果在同一数据库写事务内提交。相同编号和相同动作返回原结果并忽略本次参数，不重复执行；同一编号用于其他动作返回 `1006`。结果记录保留于 `tester_operations`，重置不删除该记录或商家登录会话。重置仅删除测试门店的订单明细、状态记录、呼叫、桌台、菜品、分类、桌台会话、事件、统计来源和相关结算记录（含按参数生成的各类数据形态），并恢复测试门店与示例数据。

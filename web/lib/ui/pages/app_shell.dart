import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/errors.dart';
import '../../core/money.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/order/order_list_controller.dart';
import '../../features/order/order_models.dart';
import '../../features/service_call/checkout.dart';
import '../../features/service_call/service_call.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import '../../features/session/tables.dart';
import 'menu_page.dart';
import 'scan_guide_page.dart';

/// 应用主壳（用户需求：主页下方三 Tab —— 主页 / 餐桌号 / 订单）。
///
/// - 扫桌台二维码 → `/t/{tableCode}`：带桌台会话进入，主页 Tab 即该桌点单（F-W001 深链不变）；
/// - 扫门店码 / 直接访问 → `/`：无桌台进入主页（引导扫桌台码开始点单）。
class AppShell extends ConsumerStatefulWidget {
  const AppShell({super.key, this.tableCode});

  /// 为 null 表示尚未绑定桌台（主页引导态）。
  final String? tableCode;

  @override
  ConsumerState<AppShell> createState() => _AppShellState();
}

class _AppShellState extends ConsumerState<AppShell> {
  int _index = 0;

  void _select(int index) {
    final code = widget.tableCode;
    // 切到订单 Tab 时刷新列表（覆盖刚提交的新单）；餐桌号 Tab 刷新占用状态。
    if (code != null && index == 2) {
      ref.invalidate(orderListProvider(code));
    }
    if (index == 1) {
      ref.invalidate(tablesProvider);
    }
    setState(() => _index = index);
  }

  @override
  Widget build(BuildContext context) {
    final code = widget.tableCode;
    return Scaffold(
      body: IndexedStack(
        index: _index,
        children: [
          // 主页：有桌台 = 该桌点单；无桌台 = 扫码引导。
          if (code != null) MenuPage(tableCode: code) else const ScanGuidePage(),
          TableInfoTab(tableCode: code, onGoOrder: () => _select(0)),
          OrdersTab(tableCode: code, onGoOrder: () => _select(0)),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: _select,
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.storefront_outlined),
            selectedIcon: Icon(Icons.storefront),
            label: '主页',
          ),
          NavigationDestination(
            icon: Icon(Icons.event_seat_outlined),
            selectedIcon: Icon(Icons.event_seat),
            label: '餐桌号',
          ),
          NavigationDestination(
            icon: Icon(Icons.receipt_long_outlined),
            selectedIcon: Icon(Icons.receipt_long),
            label: '订单',
          ),
        ],
      ),
    );
  }
}

/// 餐桌号 Tab：桌台与门店信息、会话状态、呼叫服务、桌台选择（有人/没人）。
class TableInfoTab extends ConsumerWidget {
  const TableInfoTab({super.key, required this.tableCode, required this.onGoOrder});

  final String? tableCode;
  final VoidCallback onGoOrder;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final code = tableCode;
    if (code == null) {
      // 未绑定桌台：直接提供选桌。
      return ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text('请选择餐桌',
              style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          const Text('选择桌台后即可开始点餐；也可扫描桌台二维码进入',
              style: TextStyle(fontSize: 13, color: Colors.grey)),
          const SizedBox(height: 12),
          const _TablePicker(tableCode: null),
        ],
      );
    }
    return AsyncView<TableSession>(
      async: ref.watch(sessionProvider(code)),
      onRetry: () => ref.invalidate(sessionProvider(code)),
      data: (session) => ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(16),
              boxShadow: const [BoxShadow(color: Color(0x11000000), blurRadius: 8)],
            ),
            child: Column(
              children: [
                Text(session.storeName,
                    style: const TextStyle(fontSize: 15, color: Colors.grey)),
                const SizedBox(height: 6),
                Text(session.tableName,
                    style: const TextStyle(
                        fontSize: 34, fontWeight: FontWeight.bold)),
                const SizedBox(height: 10),
                Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Icon(
                      session.storeOpen ? Icons.store : Icons.block,
                      size: 16,
                      color: session.storeOpen ? Colors.green : Colors.red,
                    ),
                    const SizedBox(width: 4),
                    Text(session.storeOpen ? '营业中' : '门店未营业',
                        style: TextStyle(
                            fontSize: 13,
                            color: session.storeOpen ? Colors.green : Colors.red)),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          if (session.storeAnnouncement.isNotEmpty)
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: Colors.orange.shade50,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Row(
                children: [
                  const Icon(Icons.campaign, size: 18),
                  const SizedBox(width: 8),
                  Expanded(
                      child: Text(session.storeAnnouncement,
                          style: const TextStyle(fontSize: 13))),
                ],
              ),
            ),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: Colors.grey.shade100,
              borderRadius: BorderRadius.circular(12),
            ),
            child: const Row(
              children: [
                Icon(Icons.schedule, size: 16, color: Colors.grey),
                SizedBox(width: 8),
                Expanded(
                  child: Text('桌台会话有效 · 30 分钟内重新进入将保留购物车',
                      style: TextStyle(fontSize: 12, color: Colors.grey)),
                ),
              ],
            ),
          ),
          const SizedBox(height: 20),
          FilledButton.icon(
            style: FilledButton.styleFrom(
                padding: const EdgeInsets.symmetric(vertical: 14)),
            onPressed: onGoOrder,
            icon: const Icon(Icons.restaurant_menu),
            label: const Text('去点单'),
          ),
          const SizedBox(height: 10),
          _CallServiceAction(tableCode: code),
          const SizedBox(height: 10),
          TextButton.icon(
            onPressed: () => context.go('/'),
            icon: const Icon(Icons.qr_code_scanner, size: 18),
            label: const Text('重新扫码 / 换桌'),
          ),
          const SizedBox(height: 8),
          const Divider(),
          const SizedBox(height: 8),
          _TablePicker(tableCode: code),
        ],
      ),
    );
  }
}

/// 桌台选择网格（选桌需求，2026-11-02）：显示每桌 有人/没人；
/// 空闲桌可点选进入，有人桌置灰不可选，当前桌高亮标注。
class _TablePicker extends ConsumerWidget {
  const _TablePicker({required this.tableCode});

  /// 当前绑定的桌台（用于高亮；null 表示尚未绑定）。
  final String? tableCode;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final async = ref.watch(tablesProvider);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            const Text('选择餐桌',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
            const Spacer(),
            IconButton(
              tooltip: '刷新桌台状态',
              icon: const Icon(Icons.refresh, size: 20),
              onPressed: () => ref.invalidate(tablesProvider),
            ),
          ],
        ),
        AsyncView<List<TableSummary>>(
          async: async,
          onRetry: () => ref.invalidate(tablesProvider),
          data: (tables) => Wrap(
            spacing: 10,
            runSpacing: 10,
            children: [
              for (final table in tables)
                _TableTile(
                  table: table,
                  isCurrent: table.code == tableCode,
                  onTap: () {
                    if (table.occupied) {
                      showToast(context, '该桌正在用餐，请选择空闲桌台');
                      return;
                    }
                    // 选桌进入：等价于扫该桌二维码（F-W001 深链）。
                    context.go('/t/${table.code}');
                  },
                ),
            ],
          ),
        ),
        const SizedBox(height: 6),
        const Text('灰色为正在用餐的桌台，点击空闲桌台即可入座点餐',
            style: TextStyle(fontSize: 11, color: Colors.grey)),
      ],
    );
  }
}

class _TableTile extends StatelessWidget {
  const _TableTile({
    required this.table,
    required this.isCurrent,
    required this.onTap,
  });

  final TableSummary table;
  final bool isCurrent;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final occupied = table.occupied;
    return GestureDetector(
      onTap: onTap,
      child: Container(
        width: 78,
        padding: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(
          color: occupied ? Colors.grey.shade200 : Colors.green.shade50,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(
            color: isCurrent
                ? Colors.deepOrange
                : (occupied ? Colors.grey.shade300 : Colors.green.shade200),
            width: isCurrent ? 2 : 1,
          ),
        ),
        child: Column(
          children: [
            Text(table.name,
                style: TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.bold,
                  color: occupied ? Colors.grey : Colors.black87,
                )),
            const SizedBox(height: 4),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Container(
                  width: 6,
                  height: 6,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: occupied ? Colors.grey : Colors.green,
                  ),
                ),
                const SizedBox(width: 4),
                Text(
                  isCurrent ? '当前' : (occupied ? '有人' : '空闲'),
                  style: TextStyle(
                    fontSize: 11,
                    color: isCurrent
                        ? Colors.deepOrange
                        : (occupied ? Colors.grey : Colors.green),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// 呼叫服务（F-W013）：表格页内为通栏按钮形态，倒计时冷却同悬浮按钮。
class _CallServiceAction extends ConsumerStatefulWidget {
  const _CallServiceAction({required this.tableCode});

  final String tableCode;

  @override
  ConsumerState<_CallServiceAction> createState() => _CallServiceActionState();
}

class _CallServiceActionState extends ConsumerState<_CallServiceAction> {
  Timer? _ticker;
  int _remaining = 0;

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  Future<void> _call() async {
    try {
      final seconds =
          await ref.read(serviceCallProvider(widget.tableCode).notifier).call();
      if (!mounted) return;
      showToast(context, '已通知服务员');
      _startCountdown(seconds);
    } catch (e) {
      if (mounted) showToast(context, describeError(e));
    }
  }

  void _startCountdown(int seconds) {
    _ticker?.cancel();
    setState(() => _remaining = seconds);
    _ticker = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      setState(() => _remaining = (_remaining - 1).clamp(0, seconds));
      if (_remaining <= 0) timer.cancel();
    });
  }

  @override
  Widget build(BuildContext context) {
    final cooling =
        ref.watch(serviceCallProvider(widget.tableCode)).cooling || _remaining > 0;
    return FilledButton.tonalIcon(
      style: FilledButton.styleFrom(
        padding: const EdgeInsets.symmetric(vertical: 14),
        backgroundColor: cooling ? Colors.grey.shade300 : null,
      ),
      onPressed: cooling ? null : _call,
      icon: const Icon(Icons.notifications_active, size: 18),
      label: Text(cooling ? '呼叫冷却中（$_remaining s）' : '呼叫服务员'),
    );
  }
}

/// 订单 Tab：本桌订单列表（本地记录 + 逐单拉详情），点击进订单状态页。
class OrdersTab extends ConsumerWidget {
  const OrdersTab({super.key, required this.tableCode, required this.onGoOrder});

  final String? tableCode;
  final VoidCallback onGoOrder;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final code = tableCode;
    if (code == null) {
      return const _NoTablePrompt(hint: '扫码绑定桌台后，可在这里查看本桌订单');
    }
    final listAsync = ref.watch(orderListProvider(code));
    final orders = listAsync.value ?? const <Order>[];
    // 合计栏：本桌全部订单金额总和（每单金额 → 总额）。
    final totalFen = orders.fold(0, (sum, o) => sum + o.totalFen);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 8, 4),
          child: Row(
            children: [
              const Text('本桌订单',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
              const Spacer(),
              IconButton(
                tooltip: '刷新',
                icon: const Icon(Icons.refresh),
                onPressed: () => ref.invalidate(orderListProvider(code)),
              ),
            ],
          ),
        ),
        Expanded(
          child: AsyncView<List<Order>>(
            async: listAsync,
            onRetry: () => ref.invalidate(orderListProvider(code)),
            data: (orders) {
              if (orders.isEmpty) {
                return Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.receipt_long,
                          size: 56, color: Colors.grey),
                      const SizedBox(height: 12),
                      const Text('还没有订单', style: TextStyle(color: Colors.grey)),
                      const SizedBox(height: 16),
                      FilledButton(
                        onPressed: onGoOrder,
                        child: const Text('去点单'),
                      ),
                    ],
                  ),
                );
              }
              return ListView.separated(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 16),
                itemCount: orders.length,
                separatorBuilder: (_, __) => const SizedBox(height: 8),
                itemBuilder: (_, i) {
                  final order = orders[i];
                  final (icon, color) = switch (order.status) {
                    OrderStatus.pendingAccept => (Icons.hourglass_top, Colors.orange),
                    OrderStatus.pendingPay => (Icons.payments, Colors.orange),
                    OrderStatus.cooking => (Icons.local_fire_department, Colors.deepOrange),
                    OrderStatus.completed => (Icons.check_circle, Colors.green),
                    OrderStatus.cancelled => (Icons.cancel, Colors.red),
                  };
                  return Card(
                    margin: EdgeInsets.zero,
                    elevation: 0,
                    child: ListTile(
                      leading: Icon(icon, color: color),
                      title: Text(
                        '${order.tableName ?? '桌台订单'} · ${order.items.length} 项',
                        style: const TextStyle(fontSize: 14),
                      ),
                      subtitle: Text(
                        '${order.status.displayText}\n${order.orderId}',
                        style: const TextStyle(fontSize: 12),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                      isThreeLine: true,
                      trailing: Text(
                        formatFen(order.totalFen),
                        style: const TextStyle(
                            fontSize: 15, fontWeight: FontWeight.bold),
                      ),
                      onTap: () =>
                          context.push('/t/$code/order/${order.orderId}'),
                    ),
                  );
                },
              );
            },
          ),
        ),
        // 底部合计栏：每单金额之和 + 结账按钮（呼叫商家结账，2026-11-02）。
        if (orders.isNotEmpty)
          Container(
            padding: const EdgeInsets.fromLTRB(16, 8, 12, 10),
            decoration: BoxDecoration(
              color: Colors.grey.shade50,
              border: Border(top: BorderSide(color: Colors.grey.shade200)),
            ),
            child: Row(
              children: [
                Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('共 ${orders.length} 单',
                        style: TextStyle(
                            fontSize: 11, color: Colors.grey.shade600)),
                    Row(
                      children: [
                        const Text('合计 ',
                            style:
                                TextStyle(fontSize: 13, color: Colors.grey)),
                        Text(
                          formatFen(totalFen),
                          style: const TextStyle(
                              fontSize: 17,
                              fontWeight: FontWeight.bold,
                              color: Colors.deepOrange),
                        ),
                      ],
                    ),
                  ],
                ),
                const Spacer(),
                _CheckoutButton(tableCode: code),
              ],
            ),
          ),
      ],
    );
  }
}

/// 结账按钮（订单页合计栏，2026-11-02）：点击经呼叫服务接口（type=checkout）
/// 呼叫商家前来结账；成功后本会话内标记「已通知结账」并禁用。
class _CheckoutButton extends ConsumerWidget {
  const _CheckoutButton({required this.tableCode});

  final String tableCode;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final checkout = ref.watch(checkoutProvider(tableCode));
    return FilledButton.icon(
      style: FilledButton.styleFrom(
        backgroundColor: checkout.notified ? Colors.green : Colors.deepOrange,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      ),
      onPressed: checkout.idle
          ? () async {
              try {
                await ref.read(checkoutProvider(tableCode).notifier).request();
                if (context.mounted) showToast(context, '已通知商家结账，请稍候');
              } catch (e) {
                if (context.mounted) showToast(context, describeError(e));
              }
            }
          : null,
      icon: checkout.notifying
          ? const SizedBox(
              width: 14,
              height: 14,
              child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
          : Icon(checkout.notified ? Icons.check_circle : Icons.point_of_sale,
              size: 16),
      label: Text(
        checkout.notifying ? '通知中…' : (checkout.notified ? '已通知结账' : '结账'),
        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.bold),
      ),
    );
  }
}

/// 未绑定桌台的 Tab 提示。
class _NoTablePrompt extends StatelessWidget {
  const _NoTablePrompt({required this.hint});

  final String hint;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.qr_code_scanner, size: 56, color: Colors.grey),
            const SizedBox(height: 12),
            Text(hint,
                textAlign: TextAlign.center,
                style: const TextStyle(color: Colors.grey)),
          ],
        ),
      ),
    );
  }
}

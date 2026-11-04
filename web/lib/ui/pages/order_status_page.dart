import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_config.dart';
import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/async_view.dart';
import '../../features/order/order_models.dart';
import '../../features/order/order_poller.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import '../widgets/app_card.dart';
import '../widgets/call_service_button.dart';
import '../widgets/order_status_visual.dart';

/// 订单状态页（F-W009 轮询刷新 + F-W011 支付指引 + F-W015 取餐号）。
class OrderStatusPage extends ConsumerStatefulWidget {
  const OrderStatusPage({super.key, required this.tableCode, required this.orderId});

  final String tableCode;
  final String orderId;

  @override
  ConsumerState<OrderStatusPage> createState() => _OrderStatusPageState();
}

class _OrderStatusPageState extends ConsumerState<OrderStatusPage> {
  AppLifecycleListener? _lifecycleListener;

  @override
  void initState() {
    super.initState();
    // ADR-0002：页面不可见暂停轮询，回前台立即刷新一次并恢复。
    _lifecycleListener = AppLifecycleListener(
      onStateChange: (state) {
        final poller = ref.read(orderPollerProvider(widget.orderId));
        if (state == AppLifecycleState.hidden || state == AppLifecycleState.paused) {
          poller.pause();
        } else if (state == AppLifecycleState.resumed) {
          poller.resume(widget.orderId);
        }
      },
    );
  }

  @override
  void dispose() {
    _lifecycleListener?.dispose(); // 离开页面停止轮询（poller 随 autoDispose 销毁）
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final sessionAsync = ref.watch(sessionProvider(widget.tableCode));
    return AsyncView<TableSession>(
      async: sessionAsync,
      onRetry: () => ref.invalidate(sessionProvider(widget.tableCode)),
      data: (session) {
        final poller = ref.watch(orderPollerProvider(widget.orderId));
        final config = ref.watch(appConfigProvider);
        return Scaffold(
          appBar: AppBar(
            title: const Text('订单进度'),
            actions: [
              IconButton(
                tooltip: '主页',
                icon: const Icon(Icons.home_outlined),
                onPressed: () => context.go('/t/${widget.tableCode}'),
              ),
            ],
          ),
          floatingActionButton:
              config.enableCallService ? CallServiceButton(tableCode: widget.tableCode) : null,
          body: ListenableBuilder(
            listenable: poller,
            builder: (context, _) {
              final order = poller.order;
              if (order == null && poller.lastError != null) {
                return ErrorRetryView(
                  error: poller.lastError!,
                  onRetry: () => poller.manualRefresh(widget.orderId),
                );
              }
              if (order == null) return const LoadingSkeleton();
              return _StatusContent(
                order: order,
                manualMode: poller.manualMode,
                degraded: poller.lastError != null,
                tableCode: widget.tableCode,
                onManualRefresh: () => poller.manualRefresh(widget.orderId),
              );
            },
          ),
        );
      },
    );
  }
}

class _StatusContent extends StatelessWidget {
  const _StatusContent({
    required this.order,
    required this.manualMode,
    required this.degraded,
    required this.tableCode,
    required this.onManualRefresh,
  });

  final Order order;
  final bool manualMode;
  final bool degraded;
  final String tableCode;
  final Future<void> Function() onManualRefresh;

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.lg),
      children: [
        _StatusCard(order: order),
        // 打包自取单：醒目取餐号（F-W015）。
        if (order.isTakeaway && order.pickupNo != null) ...[
          const SizedBox(height: AppSpacing.md),
          _PickupCard(pickupNo: order.pickupNo!),
        ],
        // 支付指引：仅待接单展示（F-W011，MVP 线下收款）。
        if (order.status == OrderStatus.pendingAccept) ...[
          const SizedBox(height: AppSpacing.md),
          _PaymentGuideCard(totalFen: order.totalFen),
        ],
        if (manualMode) ...[
          const SizedBox(height: AppSpacing.md),
          _ManualRefreshCard(onRefresh: onManualRefresh),
        ] else if (degraded) ...[
          const SizedBox(height: AppSpacing.md),
          const Text('网络波动，正在自动重试…',
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontSize: 12, color: AppColors.textTertiary)),
        ],
        const SizedBox(height: AppSpacing.md),
        _ItemsCard(order: order),
        // 再点一些（F-W010）：任意状态可见（未取消/已取消均可加菜重点），
        // 点击回点餐页（主壳主页 Tab）开新单。
        const SizedBox(height: AppSpacing.xl),
        FilledButton.tonal(
          style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 14)),
          onPressed: () => context.go('/t/$tableCode'),
          child: const Text('再点一些'),
        ),
      ],
    );
  }
}

/// 状态卡：图标 + 状态文案 + 进度时间线（美化新增，此前只有一个 40px 图标）。
class _StatusCard extends StatelessWidget {
  const _StatusCard({required this.order});

  final Order order;

  @override
  Widget build(BuildContext context) {
    final visual = statusVisual(order.status);
    return AppCard(
      child: Column(
        children: [
          Row(
            children: [
              Container(
                width: 56,
                height: 56,
                decoration: BoxDecoration(
                  color: visual.softBg,
                  shape: BoxShape.circle,
                ),
                child: Icon(visual.icon, color: visual.color, size: 28),
              ),
              const SizedBox(width: AppSpacing.md),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(order.status.displayText,
                        style: const TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.bold,
                            color: AppColors.textPrimary)),
                    if (!order.isTakeaway && order.tableName != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 2),
                        child: Text('${order.tableName}',
                            style: const TextStyle(
                                fontSize: 13, color: AppColors.textTertiary)),
                      ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.xl),
          // 进度时间线：取消单走红色终止样式（文案口径不变，F-W009）。
          OrderStatusTimeline(status: order.status),
          // 拒单原因：cancelled 且接口返回原因时必须展示；空则通用文案（F-W009）。
          if (order.status == OrderStatus.cancelled) ...[
            const SizedBox(height: AppSpacing.lg),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: AppColors.dangerSoft,
                borderRadius: BorderRadius.circular(AppRadius.md),
              ),
              child: Text(
                order.rejectReason?.isNotEmpty == true
                    ? '拒单原因：${order.rejectReason}'
                    : '商家已取消订单',
                style: const TextStyle(
                    fontSize: 13, color: AppColors.danger, height: 1.4),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// 支付指引卡（F-W011）：请向店员支付 / 到收银台支付 + 合计金额。
class _PaymentGuideCard extends StatelessWidget {
  const _PaymentGuideCard({required this.totalFen});

  final int totalFen;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: AppColors.brandSoft,
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      child: Row(
        children: [
          Container(
            width: 36,
            height: 36,
            decoration: const BoxDecoration(
              color: AppColors.card,
              shape: BoxShape.circle,
            ),
            child: const Icon(Icons.payments, color: AppColors.brand, size: 20),
          ),
          const SizedBox(width: 10),
          const Expanded(
            child: Text('请向店员支付 / 到收银台支付',
                style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    color: AppColors.brandOnSoft)),
          ),
          Text(
            formatFen(totalFen),
            style: const TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.bold,
                color: AppColors.brand),
          ),
        ],
      ),
    );
  }
}

/// 取餐号卡（F-W015）：票据风醒目展示 + 取餐指引。
class _PickupCard extends StatelessWidget {
  const _PickupCard({required this.pickupNo});

  final String pickupNo;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.lg),
      decoration: BoxDecoration(
        color: AppColors.infoSoft,
        borderRadius: BorderRadius.circular(AppRadius.md),
        border: Border.all(color: AppColors.info.withValues(alpha: 0.25)),
      ),
      child: Column(
        children: [
          const Text('取餐号',
              style: TextStyle(fontSize: 13, color: AppColors.info)),
          const SizedBox(height: AppSpacing.xs),
          Text(
            pickupNo,
            style: const TextStyle(
              fontSize: 44,
              fontWeight: FontWeight.bold,
              color: AppColors.info,
              letterSpacing: 2,
              height: 1.2,
            ),
          ),
          const SizedBox(height: AppSpacing.xs),
          const Text('请到取餐口取餐',
              style: TextStyle(
                  fontSize: 14, color: AppColors.textSecondary)),
        ],
      ),
    );
  }
}

/// 连续轮询失败 ≥3 次：手动刷新入口（F-W009 / F-W012）。
class _ManualRefreshCard extends StatelessWidget {
  const _ManualRefreshCard({required this.onRefresh});

  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: AppColors.fieldFill,
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      child: Row(
        children: [
          const Icon(Icons.cloud_off, size: 20, color: AppColors.textTertiary),
          const SizedBox(width: AppSpacing.sm),
          const Expanded(
            child: Text('网络不稳定，自动刷新连续失败，可手动刷新',
                style: TextStyle(fontSize: 13, color: AppColors.textSecondary)),
          ),
          TextButton(
            onPressed: () => onRefresh(),
            child: const Text('手动刷新'),
          ),
        ],
      ),
    );
  }
}

class _ItemsCard extends StatelessWidget {
  const _ItemsCard({required this.order});

  final Order order;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Column(
          children: [
            for (final item in order.items)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(item.displayName,
                          style: const TextStyle(
                              fontSize: 14, color: AppColors.textPrimary)),
                    ),
                    Text('×${item.quantity}',
                        style: const TextStyle(
                            fontSize: 13, color: AppColors.textTertiary)),
                    const SizedBox(width: AppSpacing.md),
                    SizedBox(
                      width: 72,
                      child: Text(
                        formatFen(item.price * item.quantity),
                        textAlign: TextAlign.right,
                        style: const TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                            color: AppColors.textPrimary),
                      ),
                    ),
                  ],
                ),
              ),
            const Divider(),
            Row(
              children: [
                const Spacer(),
                const Text('合计 ',
                    style: TextStyle(
                        fontSize: 13, color: AppColors.textSecondary)),
                Text(
                  formatFen(order.totalFen),
                  style: const TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.bold,
                      color: AppColors.brand),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

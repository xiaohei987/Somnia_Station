import 'package:flutter/material.dart';

import '../../core/theme/tokens.dart';
import '../../features/order/order_models.dart';

/// 订单状态的统一视觉映射（2026-11-02 美化需求）。
///
/// 此前「icon + color」的 switch 在 app_shell（订单列表）与 order_status_page
/// （状态卡）各写一份——现收敛到此处，并新增 [OrderStatusBadge]（列表徽章）
/// 与 [OrderStatusTimeline]（状态页进度时间线）两个形态。
({IconData icon, Color color, Color softBg}) statusVisual(OrderStatus status) {
  return switch (status) {
    OrderStatus.pendingAccept => (
        icon: Icons.hourglass_top,
        color: AppColors.warning,
        softBg: AppColors.warningSoft,
      ),
    OrderStatus.pendingPay => (
        icon: Icons.payments,
        color: AppColors.warning,
        softBg: AppColors.warningSoft,
      ),
    OrderStatus.cooking => (
        icon: Icons.local_fire_department,
        color: AppColors.brand,
        softBg: AppColors.brandSoft,
      ),
    OrderStatus.completed => (
        icon: Icons.check_circle,
        color: AppColors.success,
        softBg: AppColors.successSoft,
      ),
    OrderStatus.cancelled => (
        icon: Icons.cancel,
        color: AppColors.danger,
        softBg: AppColors.dangerSoft,
      ),
  };
}

/// 状态徽章（订单列表用）：浅底胶囊 + 小图标 + 状态文案。
class OrderStatusBadge extends StatelessWidget {
  const OrderStatusBadge({super.key, required this.status});

  final OrderStatus status;

  @override
  Widget build(BuildContext context) {
    final visual = statusVisual(status);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: visual.softBg,
        borderRadius: BorderRadius.circular(AppRadius.pill),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(visual.icon, size: 12, color: visual.color),
          const SizedBox(width: 3),
          Text(
            status.displayText,
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: visual.color,
            ),
          ),
        ],
      ),
    );
  }
}

/// 订单进度时间线（订单状态页用）：下单 → 接单 → 制作 → 完成。
///
/// 此前状态展示只有「一个 40px 图标 + 一行文字」，无进度可视化——
/// 时间线是点餐 H5 的核心视觉（f-w009 四状态文案口径不变）。
class OrderStatusTimeline extends StatelessWidget {
  const OrderStatusTimeline({super.key, required this.status});

  final OrderStatus status;

  static const _labels = ['下单', '接单', '制作', '完成'];

  @override
  Widget build(BuildContext context) {
    // 各状态下的时间线进度：done = 已完成节点数；cancelled 走红色终止样式。
    final (int done, bool cancelled) = switch (status) {
      OrderStatus.pendingPay => (1, false),
      OrderStatus.pendingAccept => (1, false),
      OrderStatus.cooking => (2, false),
      OrderStatus.completed => (4, false),
      OrderStatus.cancelled => (1, true),
    };
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (var i = 0; i < _labels.length; i++) ...[
          if (i > 0) _connector(done: done >= i, cancelled: cancelled && i == 1),
          _node(
            index: i,
            // 进行中 = 第一个未完成节点（done 为已完成数，取消时无「进行中」）。
            state: i < done
                ? _TimelineState.done
                : (cancelled ? _TimelineState.stopped : _TimelineState.none),
            cancelled: cancelled,
            isCurrent: !cancelled && i == done,
          ),
        ],
      ],
    );
  }

  Widget _node({
    required int index,
    required _TimelineState state,
    required bool cancelled,
    required bool isCurrent,
  }) {
    final activeColor = cancelled ? AppColors.danger : AppColors.brand;
    // 取消单：在「接单」节点打红叉终止。
    final isStopMark = state == _TimelineState.stopped;
    final done = state == _TimelineState.done;
    final circleColor = done
        ? activeColor
        : isStopMark
            ? AppColors.dangerSoft
            : AppColors.fieldFill;
    final borderColor = done || isStopMark || isCurrent
        ? activeColor
        : AppColors.divider;
    final icon = done
        ? Icons.check
        : isStopMark
            ? Icons.close
            : null;
    final labelColor = done || isCurrent
        ? activeColor
        : isStopMark
            ? AppColors.danger
            : AppColors.textTertiary;
    return SizedBox(
      width: 44,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 26,
            height: 26,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: circleColor,
              border: Border.all(color: borderColor, width: 1.5),
            ),
            child: Icon(icon, size: 15, color: done ? Colors.white : activeColor),
          ),
          const SizedBox(height: 6),
          Text(
            _labels[index],
            style: TextStyle(
              fontSize: 11,
              fontWeight: done || isCurrent ? FontWeight.w600 : FontWeight.normal,
              color: labelColor,
            ),
          ),
        ],
      ),
    );
  }

  Widget _connector({required bool done, required bool cancelled}) {
    return Expanded(
      child: Container(
        height: 2,
        margin: const EdgeInsets.fromLTRB(4, 12, 4, 0),
        decoration: BoxDecoration(
          color: done
              ? (cancelled ? AppColors.danger : AppColors.brand)
              : AppColors.divider,
          borderRadius: BorderRadius.circular(1),
        ),
      ),
    );
  }
}

enum _TimelineState { done, stopped, none }

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import 'empty_state.dart';
import 'qty_stepper.dart';

/// 购物车面板（F-W006）：逐项增减 / 移除 / 一键清空（二次确认）。
/// 圆角与拖拽把手由 appTheme.bottomSheetTheme 统一提供。
Future<void> showCartPanel(BuildContext context, String tableCode) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => CartPanel(tableCode: tableCode),
  );
}

class CartPanel extends ConsumerWidget {
  const CartPanel({super.key, required this.tableCode});

  final String tableCode;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final cart = ref.watch(cartProvider(tableCode));
    final controller = ref.read(cartProvider(tableCode).notifier);

    return SafeArea(
      child: SizedBox(
        height: MediaQuery.of(context).size.height * 0.62,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(
                  AppSpacing.lg, AppSpacing.xs, AppSpacing.sm, AppSpacing.sm),
              child: Row(
                children: [
                  const Text('已选菜品',
                      style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                          color: AppColors.textPrimary)),
                  const SizedBox(width: 8),
                  Text('共 ${cart.totalCount} 份',
                      style: const TextStyle(
                          fontSize: 12, color: AppColors.textTertiary)),
                  const Spacer(),
                  TextButton.icon(
                    onPressed: cart.isEmpty
                        ? null
                        : () async {
                            final confirmed = await showDialog<bool>(
                              context: context,
                              builder: (ctx) => AlertDialog(
                                title: const Text('清空购物车'),
                                content: const Text('确定清空全部已选菜品吗？'),
                                actions: [
                                  TextButton(
                                    onPressed: () => Navigator.pop(ctx, false),
                                    child: const Text('取消'),
                                  ),
                                  FilledButton(
                                    onPressed: () => Navigator.pop(ctx, true),
                                    child: const Text('清空'),
                                  ),
                                ],
                              ),
                            );
                            if (confirmed == true) {
                              controller.clear();
                              if (!context.mounted) return;
                              showToast(context, '购物车已清空',
                                  type: ToastType.success);
                            }
                          },
                    icon: const Icon(Icons.delete_outline,
                        size: 18, color: AppColors.textTertiary),
                    label: const Text('清空',
                        style: TextStyle(
                            color: AppColors.textSecondary, fontSize: 13)),
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(
              child: cart.isEmpty
                  ? const EmptyState(
                      icon: Icons.shopping_cart_outlined,
                      title: '购物车是空的',
                      subtitle: '去菜单挑几样喜欢的菜品吧',
                    )
                  : ListView.builder(
                      padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
                      itemCount: cart.lines.length,
                      itemBuilder: (_, i) {
                        final line = cart.lines[i];
                        return Padding(
                          padding: const EdgeInsets.symmetric(
                              horizontal: AppSpacing.lg, vertical: 6),
                          child: Row(
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(line.displayName,
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                            fontSize: 14,
                                            color: AppColors.textPrimary)),
                                    const SizedBox(height: 2),
                                    Text(
                                      line.soldOut
                                          ? '${formatFen(line.unitPrice)} · 不可售或规格失效，请移除重选'
                                          : line.pendingPrice != null
                                              ? '原价 ${formatFen(line.unitPrice)} → 新价 ${formatFen(line.pendingPrice!)}'
                                          : formatFen(line.unitPrice),
                                      style: TextStyle(
                                        fontSize: 12,
                                        color: line.soldOut
                                            ? AppColors.danger
                                            : AppColors.textTertiary,
                                      ),
                                    ),
                                    if (line.pendingPrice != null && !line.soldOut)
                                      TextButton(
                                        onPressed: () => controller.confirmPrice(line.key),
                                        child: const Text('确认新价格'),
                                      ),
                                  ],
                                ),
                              ),
                              QtyStepper(
                                quantity: line.quantity,
                                incrementDisabled: line.soldOut || line.pendingPrice != null || line.quantity >= 99,
                                semanticSubject: line.dishName,
                                onIncrement: () => controller.increment(line.key),
                                onDecrement: () => controller.decrement(line.key),
                              ),
                            ],
                          ),
                        );
                      },
                    ),
            ),
            Container(
              padding: const EdgeInsets.fromLTRB(
                  AppSpacing.lg, 10, AppSpacing.lg, 10),
              decoration: const BoxDecoration(
                color: AppColors.card,
                border: Border(top: BorderSide(color: AppColors.divider)),
              ),
              child: Row(
                children: [
                  const Text('合计 ',
                      style: TextStyle(
                          fontSize: 13, color: AppColors.textSecondary)),
                  Text(
                    formatFen(cart.totalFen),
                    style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.bold,
                        color: AppColors.brand),
                  ),
                  const Spacer(),
                  FilledButton(
                    onPressed: cart.isEmpty ? null : () => Navigator.pop(context),
                    child: const Text('返回修改'),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

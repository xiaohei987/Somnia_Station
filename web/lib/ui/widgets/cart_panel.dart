import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import 'qty_stepper.dart';

/// 购物车面板（F-W006）：逐项增减 / 移除 / 一键清空（二次确认）。
Future<void> showCartPanel(BuildContext context, String tableCode) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16))),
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
              padding: const EdgeInsets.fromLTRB(16, 12, 8, 4),
              child: Row(
                children: [
                  const Text('已选菜品',
                      style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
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
                              showToast(context, '购物车已清空');
                            }
                          },
                    icon: const Icon(Icons.delete_outline, size: 18),
                    label: const Text('清空'),
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(
              child: cart.isEmpty
                  ? const Center(child: Text('购物车是空的', style: TextStyle(color: Colors.grey)))
                  : ListView.builder(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      itemCount: cart.lines.length,
                      itemBuilder: (_, i) {
                        final line = cart.lines[i];
                        return Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
                          child: Row(
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(line.displayName,
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(fontSize: 14)),
                                    const SizedBox(height: 2),
                                    Text(
                                      line.soldOut
                                          ? '${formatFen(line.unitPrice)} · 已售罄'
                                          : formatFen(line.unitPrice),
                                      style: TextStyle(
                                        fontSize: 12,
                                        color: line.soldOut ? Colors.red : Colors.grey.shade600,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              QtyStepper(
                                quantity: line.quantity,
                                incrementDisabled: line.soldOut || line.quantity >= 99,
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
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              decoration: BoxDecoration(
                color: Colors.grey.shade50,
                border: Border(top: BorderSide(color: Colors.grey.shade200)),
              ),
              child: Row(
                children: [
                  Text('合计 ',
                      style: TextStyle(fontSize: 13, color: Colors.grey.shade700)),
                  Text(
                    formatFen(cart.totalFen),
                    style: const TextStyle(
                        fontSize: 17, fontWeight: FontWeight.bold, color: Colors.deepOrange),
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

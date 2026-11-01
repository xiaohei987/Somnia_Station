import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../features/cart/cart_controller.dart';

/// 底部常驻购物车栏（F-W006）：已选数量 + 合计金额 + 去结算。
/// 点左侧购物车图标展开面板；「去结算」直接进入下单确认页（F-W007）。
class CartBar extends ConsumerWidget {
  const CartBar({
    super.key,
    required this.tableCode,
    required this.onOpenCart,
    required this.onCheckout,
  });

  final String tableCode;
  final VoidCallback onOpenCart;
  final VoidCallback onCheckout;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final cart = ref.watch(cartProvider(tableCode));
    final enabled = cart.ready && !cart.isEmpty;

    return SafeArea(
      top: false,
      child: Container(
        color: const Color(0xFF2B2B2B),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: Row(
          children: [
            GestureDetector(
              onTap: onOpenCart,
              child: Stack(
                clipBehavior: Clip.none,
                children: [
                  const Icon(Icons.shopping_cart, color: Colors.white, size: 28),
                  if (cart.totalCount > 0)
                    Positioned(
                      right: -6,
                      top: -6,
                      child: Container(
                        padding: const EdgeInsets.all(3),
                        decoration: const BoxDecoration(
                          color: Colors.deepOrange,
                          shape: BoxShape.circle,
                        ),
                        child: Text(
                          '${cart.totalCount}',
                          style: const TextStyle(color: Colors.white, fontSize: 10),
                        ),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                enabled ? formatFen(cart.totalFen) : '购物车是空的',
                style: TextStyle(
                  color: enabled ? Colors.white : Colors.grey,
                  fontSize: 16,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ),
            FilledButton(
              style: FilledButton.styleFrom(
                backgroundColor: enabled ? Colors.deepOrange : Colors.grey.shade700,
                foregroundColor: enabled ? Colors.white : Colors.grey,
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 10),
              ),
              onPressed: enabled ? onCheckout : null,
              child: const Text('去结算'),
            ),
          ],
        ),
      ),
    );
  }
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../features/cart/cart_controller.dart';
import 'press_scale.dart';

/// 底部常驻购物车栏（F-W006）：已选数量 + 合计金额 + 去结算。
/// 点左侧购物车图标展开面板；「去结算」直接进入下单确认页（F-W007）。
///
/// 2026-11-02 美化：由深灰直角平铺条升级为悬浮胶囊（暖炭底 + 柔影 +
/// 品牌橙结算钮），是整站的视觉签名件。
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
        margin: const EdgeInsets.fromLTRB(12, 0, 12, 8),
        height: 56,
        padding: const EdgeInsets.fromLTRB(8, 6, 6, 6),
        decoration: BoxDecoration(
          color: AppColors.cartBar,
          borderRadius: BorderRadius.circular(AppRadius.pill),
          boxShadow: AppShadows.floating,
        ),
        child: Row(
          children: [
            GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: cart.isEmpty ? null : onOpenCart,
              child: Semantics(
                // Semantics(button) 暴露到 semantics DOM（ADR-0004 D7，屏幕阅读器可用）。
                button: true,
                label: '打开购物车',
                child: PressScale(
                child: Stack(
                  clipBehavior: Clip.none,
                  children: [
                    Container(
                      width: 44,
                      height: 44,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: enabled
                            ? AppColors.brand
                            : Colors.white.withValues(alpha: 0.12),
                      ),
                      child: Icon(
                        Icons.shopping_cart_outlined,
                        color: enabled ? Colors.white : AppColors.onDarkMuted,
                        size: 22,
                      ),
                    ),
                    // 数量角标：白描边橙底，深底上更醒目。
                    if (cart.totalCount > 0)
                      Positioned(
                        right: -4,
                        top: -4,
                        child: Container(
                          constraints: const BoxConstraints(minWidth: 18),
                          padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
                          decoration: BoxDecoration(
                            color: AppColors.brand,
                            shape: cart.totalCount > 99
                                ? BoxShape.rectangle
                                : BoxShape.circle,
                            borderRadius: cart.totalCount > 99
                                ? BorderRadius.circular(AppRadius.pill)
                                : null,
                            border: Border.all(color: AppColors.cartBar, width: 1.5),
                          ),
                          child: Text(
                            cart.totalCount > 99 ? '99+' : '${cart.totalCount}',
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 10,
                              fontWeight: FontWeight.bold,
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                enabled ? formatFen(cart.totalFen) : '购物车是空的',
                style: TextStyle(
                  color: enabled ? Colors.white : AppColors.onDarkMuted,
                  fontSize: 17,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ),
            const SizedBox(width: 8),
            FilledButton(
              style: FilledButton.styleFrom(
                minimumSize: const Size(96, 44),
                padding: const EdgeInsets.symmetric(horizontal: 20),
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

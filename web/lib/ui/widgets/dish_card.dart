import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/cart/cart_models.dart';
import '../../features/menu/menu_models.dart';
import '../../features/menu/menu_providers.dart';
import 'app_card.dart';
import 'dish_image.dart';
import 'press_scale.dart';
import 'step_button.dart';

/// 菜品卡片（F-W003）：图 / 名 / 价 / 月销；售罄整体置灰 + 标注。
/// 右侧数量控件（2026-11-02 需求）：未加购显示「+」（多规格弹面板）；
/// 已加购显示「− 数量 +」步进器，「+」按上次所选规格直接加购（无记忆再弹面板）。
///
/// 2026-11-02 美化：内嵌圆角菜品图（DishImage 渐显）、柔影卡片、
/// 加购 / 步进钮统一视觉 + 按压缩放 + 40pt 触达区。
/// 注意：三个 GestureDetector 上的 ValueKey 是测试锚点，勿移。
class DishCard extends ConsumerWidget {
  const DishCard({
    super.key,
    required this.tableCode,
    required this.dish,
    required this.onAdd,
    required this.onOpenDetail,
  });

  final String tableCode;
  final Dish dish;
  final VoidCallback onAdd;
  final VoidCallback onOpenDetail;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final soldout = dish.isSoldout;
    final cart = ref.watch(cartProvider(tableCode));
    final lines = [
      for (final line in cart.lines)
        if (line.dishId == dish.id) line,
    ];
    final quantity = lines.fold(0, (sum, l) => sum + l.quantity);
    final rememberedSkuId = ref.read(lastSkuByDishProvider)[dish.id];
    CartLine? preferredLine;
    for (final line in lines) {
      if (line.skuId == rememberedSkuId) {
        preferredLine = line;
        break;
      }
    }
    preferredLine ??= lines.isEmpty ? null : lines.first;
    // final 局部变量：让空检查提升对下方闭包生效。
    final CartLine? line = preferredLine;

    return Opacity(
      opacity: soldout ? 0.55 : 1,
      child: AppCard(
        padding: EdgeInsets.zero,
        onTap: onOpenDetail,
        child: SizedBox(
          height: 92,
          child: Row(
            children: [
              Padding(
                padding: const EdgeInsets.only(left: 12, top: 12, bottom: 12),
                child: SizedBox(
                  width: 68,
                  height: 68,
                  child: Stack(
                    fit: StackFit.expand,
                    children: [
                      // Hero 与详情页大图同标签：卡片 → 详情转场图片连续飞行。
                      Hero(
                        tag: 'dish_${dish.id}',
                        child: DishImage(
                          image: dish.image,
                          borderRadius: BorderRadius.circular(AppRadius.md),
                        ),
                      ),
                      if (soldout)
                        Container(
                          decoration: BoxDecoration(
                            color: AppColors.scrimSoldout,
                            borderRadius: BorderRadius.circular(AppRadius.md),
                          ),
                          child: const Center(
                            child: Text(
                              '售罄',
                              style: TextStyle(
                                color: Colors.white,
                                fontSize: 13,
                                fontWeight: FontWeight.bold,
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 10),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        dish.name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w600,
                            color: AppColors.textPrimary),
                      ),
                      if (dish.description.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(top: 2),
                          child: Text(
                            dish.description,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                                fontSize: 12, color: AppColors.textTertiary),
                          ),
                        ),
                      const Spacer(),
                      Row(
                        children: [
                          Text(
                            formatFen(dish.price),
                            style: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.bold,
                              color:
                                  soldout ? AppColors.textTertiary : AppColors.brand,
                            ),
                          ),
                          const SizedBox(width: 8),
                          if (dish.monthlySales != null) ...[
                            const Icon(Icons.local_fire_department,
                                size: 12, color: AppColors.warning),
                            const SizedBox(width: 2),
                            Text('月销 ${dish.monthlySales}',
                                style: const TextStyle(
                                    fontSize: 11,
                                    color: AppColors.textTertiary)),
                          ],
                          const Spacer(),
                          if (dish.hasSpecs && quantity == 0 && !soldout)
                            const Text('选规格',
                                style: TextStyle(
                                    fontSize: 11,
                                    color: AppColors.textTertiary)),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
              _RightControl(
                dish: dish,
                soldout: soldout,
                quantity: quantity,
                canIncrement: line != null &&
                    !line.soldOut &&
                    line.quantity < 99,
                onAdd: onAdd,
                onIncrement: line == null
                    ? null
                    : () {
                        if (line.soldOut || line.quantity >= 99) return;
                        ref
                            .read(cartProvider(tableCode).notifier)
                            .increment(line.key);
                      },
                onDecrement: line == null
                    ? null
                    : () => ref
                        .read(cartProvider(tableCode).notifier)
                        .decrement(line.key),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// 卡片右侧控件：数量 0 → 加购按钮；>0 → 步进器。
/// GestureDetector 上的 ValueKey 是 widget 测试锚点（dish_card_stepper_test），
/// 且测试断言其 onTap 是否为 null（售罄禁加），故手势结构保持不变。
class _RightControl extends StatelessWidget {
  const _RightControl({
    required this.dish,
    required this.soldout,
    required this.quantity,
    required this.canIncrement,
    required this.onAdd,
    required this.onIncrement,
    required this.onDecrement,
  });

  final Dish dish;
  final bool soldout;
  final int quantity;
  final bool canIncrement;
  final VoidCallback onAdd;
  final VoidCallback? onIncrement;
  final VoidCallback? onDecrement;

  @override
  Widget build(BuildContext context) {
    if (quantity == 0) {
      // 26px 视觉 + 10px 命中外扩 = 46pt 触达区。
      return GestureDetector(
        key: ValueKey('add_${dish.id}'),
        behavior: HitTestBehavior.opaque,
        onTap: soldout ? null : onAdd,
        // Semantics(button) 暴露点按到 semantics DOM（ADR-0004 D7，屏幕阅读器可用）。
        child: Semantics(
          button: true,
          label: '加购${dish.name}',
          child: Padding(
            padding: const EdgeInsets.all(10),
            child: PressScale(
              child: StepRoundButton(
                icon: Icons.add,
                filled: true,
                enabled: !soldout,
              ),
            ),
          ),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 4),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          GestureDetector(
            key: ValueKey('dec_${dish.id}'),
            behavior: HitTestBehavior.opaque,
            onTap: onDecrement,
            child: Semantics(
              button: true,
              label: '减少${dish.name}数量',
              child: const Padding(
                padding: EdgeInsets.all(8),
                child: PressScale(
                  child: StepRoundButton(
                      icon: Icons.remove, filled: false, enabled: true),
                ),
              ),
            ),
          ),
          SizedBox(
            width: 28,
            child: Text(
              '$quantity',
              textAlign: TextAlign.center,
              style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.bold,
                  color: AppColors.textPrimary),
            ),
          ),
          GestureDetector(
            key: ValueKey('inc_${dish.id}'),
            behavior: HitTestBehavior.opaque,
            onTap: canIncrement ? onIncrement : null,
            child: Semantics(
              button: true,
              label: '增加${dish.name}数量',
              child: Padding(
                padding: const EdgeInsets.all(8),
                child: PressScale(
                  child: StepRoundButton(
                    icon: Icons.add,
                    filled: true,
                    enabled: canIncrement,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

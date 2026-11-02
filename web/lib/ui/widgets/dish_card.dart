import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/cart/cart_models.dart';
import '../../features/menu/menu_models.dart';
import '../../features/menu/menu_providers.dart';

/// 菜品卡片（F-W003）：图 / 名 / 价 / 月销；售罄整体置灰 + 标注。
/// 右侧数量控件（2026-11-02 需求）：未加购显示「+」（多规格弹面板）；
/// 已加购显示「− 数量 +」步进器，「+」按上次所选规格直接加购（无记忆再弹面板）。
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
      child: Card(
        margin: EdgeInsets.zero,
        elevation: 0,
        color: Colors.white,
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onOpenDetail,
          child: SizedBox(
            height: 92,
            child: Row(
              children: [
                _DishImage(image: dish.image, soldout: soldout),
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
                              fontSize: 15, fontWeight: FontWeight.w600),
                        ),
                        if (dish.description.isNotEmpty)
                          Padding(
                            padding: const EdgeInsets.only(top: 2),
                            child: Text(
                              dish.description,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                  fontSize: 12, color: Colors.grey.shade600),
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
                                color: soldout ? Colors.grey : Colors.deepOrange,
                              ),
                            ),
                            const SizedBox(width: 8),
                            if (dish.monthlySales != null)
                              Text('月销 ${dish.monthlySales}',
                                  style: TextStyle(
                                      fontSize: 11,
                                      color: Colors.grey.shade600)),
                            const Spacer(),
                            if (dish.hasSpecs && quantity == 0 && !soldout)
                              Text('选规格',
                                  style: TextStyle(
                                      fontSize: 11,
                                      color: Colors.grey.shade600)),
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
      ),
    );
  }
}

/// 卡片右侧控件：数量 0 → 加购按钮；>0 → 步进器。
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
      return Padding(
        padding: const EdgeInsets.all(10),
        child: GestureDetector(
          key: ValueKey('add_${dish.id}'),
          onTap: soldout ? null : onAdd,
          child: Container(
            width: 26,
            height: 26,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: soldout ? Colors.grey.shade300 : Colors.deepOrange,
            ),
            child: Icon(Icons.add,
                size: 18, color: soldout ? Colors.grey : Colors.white),
          ),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 8),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _roundButton(
            key: ValueKey('dec_${dish.id}'),
            icon: Icons.remove,
            onTap: onDecrement,
            filled: false,
          ),
          SizedBox(
            width: 26,
            child: Text(
              '$quantity',
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 14, fontWeight: FontWeight.bold),
            ),
          ),
          _roundButton(
            key: ValueKey('inc_${dish.id}'),
            icon: Icons.add,
            onTap: canIncrement ? onIncrement : null,
            filled: true,
          ),
        ],
      ),
    );
  }

  Widget _roundButton({
    required Key key,
    required IconData icon,
    required VoidCallback? onTap,
    required bool filled,
  }) {
    return GestureDetector(
      key: key,
      onTap: onTap,
      child: Container(
        width: 24,
        height: 24,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: onTap == null
              ? Colors.grey.shade200
              : (filled ? Colors.deepOrange : Colors.white),
          border: Border.all(
            color: onTap == null
                ? Colors.grey.shade300
                : (filled ? Colors.deepOrange : Colors.deepOrange),
          ),
        ),
        child: Icon(
          icon,
          size: 15,
          color: onTap == null
              ? Colors.grey
              : (filled ? Colors.white : Colors.deepOrange),
        ),
      ),
    );
  }
}

/// 图片：懒加载（进入视口才请求）+ 失败 / 空 URL 占位（F-W003）。
class _DishImage extends StatelessWidget {
  const _DishImage({required this.image, required this.soldout});

  final String image;
  final bool soldout;

  @override
  Widget build(BuildContext context) {
    Widget child;
    if (image.isEmpty) {
      child = const ColoredBox(
        color: Color(0xFFF0F0F0),
        child: Center(child: Icon(Icons.restaurant, color: Colors.grey)),
      );
    } else {
      child = Image.network(
        image,
        fit: BoxFit.cover,
        errorBuilder: (_, __, ___) => const ColoredBox(
          color: Color(0xFFF0F0F0),
          child: Center(child: Icon(Icons.broken_image, color: Colors.grey)),
        ),
      );
    }
    return SizedBox(
      width: 92,
      height: 92,
      child: Stack(
        fit: StackFit.expand,
        children: [
          child,
          if (soldout)
            const ColoredBox(
              color: Color(0x66000000),
              child: Center(
                child: Text('售罄',
                    style:
                        TextStyle(color: Colors.white, fontWeight: FontWeight.bold)),
              ),
            ),
        ],
      ),
    );
  }
}

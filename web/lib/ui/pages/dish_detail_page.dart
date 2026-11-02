import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/money.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/menu/menu_models.dart';
import '../../features/menu/menu_providers.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import '../widgets/spec_select_sheet.dart';

/// 菜品详情（F-W005）：大图 / 名称 / 价格 / 描述 / 月销；可直接加购，
/// 多规格先选规格（F-W014）；售罄不可加购。
class DishDetailPage extends ConsumerWidget {
  const DishDetailPage({super.key, required this.tableCode, required this.dishId});

  final String tableCode;
  final String dishId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final sessionAsync = ref.watch(sessionProvider(tableCode));
    return AsyncView<TableSession>(
      async: sessionAsync,
      onRetry: () => ref.invalidate(sessionProvider(tableCode)),
      data: (_) {
        final menuAsync = ref.watch(menuProvider(tableCode));
        return AsyncView<MenuData>(
          async: menuAsync,
          onRetry: () => ref.invalidate(menuProvider(tableCode)),
          data: (menu) {
            final dish = menu.dishById[dishId];
            if (dish == null) {
              return Scaffold(
                appBar: AppBar(),
                body: const Center(child: Text('菜品不存在或已下架')),
              );
            }
            return _DetailScaffold(
              tableCode: tableCode,
              dish: dish,
              onAdd: (sku) {
                ref.read(cartProvider(tableCode).notifier).add(dish, sku);
                // 同步卡片步进器的规格记忆（菜单页「+」直接加同规格）。
                if (sku != null) {
                  ref.read(lastSkuByDishProvider.notifier).state = {
                    ...ref.read(lastSkuByDishProvider),
                    dish.id: sku.skuId,
                  };
                }
                showToast(context, '已加入购物车');
                Navigator.of(context).pop(); // 返回菜单页（保持在原分类位置）
              },
              onSoldoutTap: () => showToast(context, '该菜品已售罄'),
            );
          },
        );
      },
    );
  }
}

class _DetailScaffold extends StatelessWidget {
  const _DetailScaffold({
    required this.tableCode,
    required this.dish,
    required this.onAdd,
    required this.onSoldoutTap,
  });

  final String tableCode;
  final Dish dish;
  final void Function(Sku? sku) onAdd;
  final VoidCallback onSoldoutTap;

  @override
  Widget build(BuildContext context) {
    final soldout = dish.isSoldout;
    return Scaffold(
      appBar: AppBar(
        actions: [
          IconButton(
            tooltip: '主页',
            icon: const Icon(Icons.home_outlined),
            onPressed: () => context.go('/t/$tableCode'),
          ),
        ],
      ),
      body: ListView(
        children: [
          AspectRatio(
            aspectRatio: 16 / 9,
            child: dish.image.isEmpty
                ? const ColoredBox(
                    color: Color(0xFFF0F0F0),
                    child: Center(child: Icon(Icons.restaurant, size: 56, color: Colors.grey)),
                  )
                : Image.network(
                    dish.image,
                    fit: BoxFit.cover,
                    errorBuilder: (_, __, ___) => const ColoredBox(
                      color: Color(0xFFF0F0F0),
                      child: Center(
                          child: Icon(Icons.broken_image, size: 56, color: Colors.grey)),
                    ),
                  ),
          ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(
                      formatFen(dish.price),
                      style: const TextStyle(
                          fontSize: 24,
                          fontWeight: FontWeight.bold,
                          color: Colors.deepOrange),
                    ),
                    const SizedBox(width: 12),
                    if (dish.monthlySales != null)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 4),
                        child: Text('月销 ${dish.monthlySales}',
                            style: TextStyle(fontSize: 13, color: Colors.grey.shade600)),
                      ),
                    if (soldout) ...[
                      const Spacer(),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                        decoration: BoxDecoration(
                          color: Colors.grey.shade300,
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: const Text('售罄',
                            style: TextStyle(fontSize: 12, fontWeight: FontWeight.bold)),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 8),
                Text(dish.name, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.bold)),
                if (dish.description.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Text(dish.description,
                      style: TextStyle(fontSize: 14, color: Colors.grey.shade700, height: 1.5)),
                ],
                if (dish.hasSpecs) ...[
                  const SizedBox(height: 12),
                  for (final group in dish.specs!)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 4),
                      child: Text(
                        '${group.name}：${group.options.map((o) => o.name).join(' / ')}',
                        style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                      ),
                    ),
                ],
              ],
            ),
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: SizedBox(
            width: double.infinity,
            child: FilledButton(
              style: FilledButton.styleFrom(
                padding: const EdgeInsets.symmetric(vertical: 14),
                backgroundColor: soldout ? Colors.grey : null,
              ),
              onPressed: () {
                if (soldout) {
                  onSoldoutTap();
                  return;
                }
                if (dish.hasSpecs) {
                  showSpecSelectSheet(context, dish, onAdd: onAdd);
                  return;
                }
                onAdd(null);
              },
              child: Text(soldout ? '已售罄' : (dish.hasSpecs ? '选择规格加入购物车' : '加入购物车')),
            ),
          ),
        ),
      ),
    );
  }
}

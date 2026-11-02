import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/menu/menu_models.dart';
import '../../features/menu/menu_providers.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import '../widgets/dish_image.dart';
import '../widgets/empty_state.dart';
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
                body: const EmptyState(
                  icon: Icons.no_food_outlined,
                  title: '菜品不存在或已下架',
                ),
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
                showToast(context, '已加入购物车', type: ToastType.success);
                Navigator.of(context).pop(); // 返回菜单页（保持在原分类位置）
              },
              onSoldoutTap: () => showToast(context, '该菜品已售罄',
                  type: ToastType.error),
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
        padding: EdgeInsets.zero,
        children: [
          // 大图（F-W005）：与菜单卡片共用 Hero 标签，转场有连续性。
          Hero(
            tag: 'dish_${dish.id}',
            child: AspectRatio(
              aspectRatio: 16 / 9,
              child: DishImage(image: dish.image),
            ),
          ),
          // 白色信息面板：顶部圆角压在背景色上，与图片形成层次。
          Container(
            decoration: const BoxDecoration(
              color: AppColors.card,
              borderRadius: BorderRadius.vertical(top: Radius.circular(AppRadius.xl)),
            ),
            padding: const EdgeInsets.all(AppSpacing.lg),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(
                      formatFen(dish.price),
                      style: const TextStyle(
                          fontSize: 26,
                          fontWeight: FontWeight.bold,
                          color: AppColors.brand),
                    ),
                    const SizedBox(width: AppSpacing.md),
                    if (dish.monthlySales != null)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 5),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            const Icon(Icons.local_fire_department,
                                size: 14, color: AppColors.warning),
                            const SizedBox(width: 2),
                            Text('月销 ${dish.monthlySales}',
                                style: const TextStyle(
                                    fontSize: 13,
                                    color: AppColors.textTertiary)),
                          ],
                        ),
                      ),
                    if (soldout) ...[
                      const Spacer(),
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 10, vertical: 4),
                        decoration: BoxDecoration(
                          color: AppColors.fieldFill,
                          borderRadius: BorderRadius.circular(AppRadius.pill),
                          border: Border.all(color: AppColors.divider),
                        ),
                        child: const Text('售罄',
                            style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.bold,
                                color: AppColors.textSecondary)),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: AppSpacing.sm),
                Text(dish.name,
                    style: const TextStyle(
                        fontSize: 20,
                        fontWeight: FontWeight.bold,
                        color: AppColors.textPrimary)),
                if (dish.description.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.md),
                  Text(dish.description,
                      style: const TextStyle(
                          fontSize: 14,
                          color: AppColors.textSecondary,
                          height: 1.6)),
                ],
                if (dish.hasSpecs) ...[
                  const SizedBox(height: AppSpacing.md),
                  for (final group in dish.specs!)
                    Padding(
                      padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                      child: Text(
                        '${group.name}：${group.options.map((o) => o.name).join(' / ')}',
                        style: const TextStyle(
                            fontSize: 12, color: AppColors.textTertiary),
                      ),
                    ),
                ],
              ],
            ),
          ),
        ],
      ),
      bottomNavigationBar: Container(
        decoration: const BoxDecoration(
          color: AppColors.card,
          border: Border(top: BorderSide(color: AppColors.divider)),
        ),
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(
                AppSpacing.lg, AppSpacing.sm, AppSpacing.lg, AppSpacing.md),
            child: SizedBox(
              width: double.infinity,
              child: FilledButton(
                style: FilledButton.styleFrom(
                  padding: const EdgeInsets.symmetric(vertical: 14),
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
      ),
    );
  }
}

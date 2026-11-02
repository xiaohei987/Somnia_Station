import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/storage/local_store.dart';
import '../cart/cart_controller.dart';
import '../cart/cart_models.dart';
import 'order_models.dart';
import 'order_repository.dart';

/// 提交订单状态（F-W008：提交按钮 loading 防重复提交）。
enum SubmitPhase { idle, submitting }

class SubmitController extends FamilyNotifier<SubmitPhase, String> {
  @override
  SubmitPhase build(String tableCode) => SubmitPhase.idle;

  bool get isSubmitting => state == SubmitPhase.submitting;

  /// 提交订单。成功：清空购物车 + 记录最近订单入口，返回订单；
  /// 失败：抛出原始异常（购物车保留），由 UI 统一提示（F-W008）。
  Future<Order> submit({
    required CartState cart,
    int? diners,
    String? note,
    DiningType diningType = DiningType.dineIn,
  }) async {
    if (isSubmitting) throw StateError('正在提交中');
    state = SubmitPhase.submitting;
    try {
      final order = await ref.read(orderRepositoryProvider).submit(
            items: [
              for (final line in cart.lines)
                (dishId: line.dishId, skuId: line.skuId, quantity: line.quantity),
            ],
            diners: diners,
            note: note,
            diningType: diningType,
          );
      // 成功 → 清空购物车（F-W008）+ 记录订单（订单页 Tab / 最近订单入口）。
      ref.read(cartProvider(arg).notifier).clear();
      final store = ref.read(localStoreProvider);
      await store.writeLastOrder(arg, order.orderId);
      await store.appendOrderId(arg, order.orderId);
      return order;
    } finally {
      state = SubmitPhase.idle;
    }
  }
}

final submitProvider =
    NotifierProvider.family<SubmitController, SubmitPhase, String>(SubmitController.new);

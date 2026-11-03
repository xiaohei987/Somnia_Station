import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/storage/local_store.dart';
import 'order_models.dart';
import 'order_repository.dart';

/// 本桌订单列表（订单页 Tab）。
///
/// v1 接口没有「订单列表」端点（order.md 仅 下单 / 详情），此处按本地记录的
/// 订单 ID（下单成功时写入，最多 20 条）逐单调用 GET /orders/{id} 拉详情；
/// 单条拉取失败（如服务端已不存在）则跳过，不影响其余展示。
class OrderListController extends FamilyAsyncNotifier<List<Order>, String> {
  @override
  Future<List<Order>> build(String tableCode) async {
    final ids = ref.watch(localStoreProvider).readOrderIds(tableCode);
    if (ids.isEmpty) return const [];
    final repo = ref.watch(orderRepositoryProvider);
    final orders = <Order>[];
    for (final id in ids) {
      try {
        orders.add(await repo.getOrder(id));
      } catch (_) {
        // 已失效的订单记录直接忽略。
      }
    }
    return orders;
  }
}

final orderListProvider =
    AsyncNotifierProvider.family<OrderListController, List<Order>, String>(
  OrderListController.new,
);

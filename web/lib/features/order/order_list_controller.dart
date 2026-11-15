import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../session/session_controller.dart';
import 'order_models.dart';
import 'order_repository.dart';

/// 本桌订单列表以服务端当前桌台会话为准，不依赖本地最近订单上限。
class OrderListController extends FamilyAsyncNotifier<List<Order>, String> {
  @override
  Future<List<Order>> build(String tableCode) async {
    final repo = ref.watch(orderRepositoryProvider);
    await ref.watch(sessionProvider(tableCode).future);
    return repo.getOrders(tableCode);
  }
}

final orderListProvider =
    AsyncNotifierProvider.family<OrderListController, List<Order>, String>(
  OrderListController.new,
);

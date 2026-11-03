import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import 'order_models.dart';

/// 订单仓库（接口：顾客下单 POST /orders、订单详情 GET /orders/{id}）。
class OrderRepository {
  OrderRepository(this._dio);

  final Dio _dio;

  /// 提交订单（F-W008）：金额以服务端计算为准；写请求不自动重试。
  Future<Order> submit({
    required List<({String dishId, String? skuId, int quantity})> items,
    int? diners,
    String? note,
    DiningType diningType = DiningType.dineIn,
  }) async {
    final res = await _dio.post<dynamic>('/api/v1/orders', data: {
      'diningType': diningType.value,
      'items': [
        for (final item in items)
          {
            'dishId': item.dishId,
            if (item.skuId != null) 'skuId': item.skuId,
            'quantity': item.quantity,
          },
      ],
      if (diningType != DiningType.takeaway && diners != null) 'diners': diners,
      if (note != null && note.isNotEmpty) 'note': note,
    });
    return Order.fromJson((res.data as Map).cast<String, dynamic>());
  }

  /// 订单详情（F-W009 轮询专用；只读）。
  Future<Order> getOrder(String orderId) async {
    final res = await _dio.get<dynamic>('/api/v1/orders/$orderId');
    return Order.fromJson((res.data as Map).cast<String, dynamic>());
  }
}

final orderRepositoryProvider =
    Provider<OrderRepository>((ref) => OrderRepository(ref.watch(apiClientProvider)));

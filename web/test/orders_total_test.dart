import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:somnia_station_web/features/order/order_list_controller.dart';
import 'package:somnia_station_web/features/order/order_models.dart';
import 'package:somnia_station_web/ui/pages/app_shell.dart';

Order order(String id, OrderStatus status, int total) => Order(
  orderId:id, status:status, diningType:DiningType.dineIn, totalFen:total,
  items:const [], createdAt:DateTime(2026), rejectReason:null, tableName:'3号桌', pickupNo:null,
);

class FixedOrders extends OrderListController {
  @override
  Future<List<Order>> build(String tableCode) async => [
    order('active', OrderStatus.cooking, 500),
    order('cancelled', OrderStatus.cancelled, 700),
  ];
}

void main() {
  testWidgets('订单合计排除取消订单并明确不是待收金额', (tester) async {
    await tester.pumpWidget(ProviderScope(
      overrides:[orderListProvider.overrideWith(FixedOrders.new)],
      child: MaterialApp(home: Scaffold(body: OrdersTab(tableCode:'t1', onGoOrder:() {}))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('有效订单合计 '), findsOneWidget);
    expect(find.text('¥5'), findsNWidgets(2));
    expect(find.text('¥12'), findsNothing);
  });
}

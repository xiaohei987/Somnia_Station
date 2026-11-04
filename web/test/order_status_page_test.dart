import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/order/order_models.dart';
import 'package:somnia_station_web/features/order/order_poller.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';
import 'package:somnia_station_web/ui/pages/order_status_page.dart';

/// 订单状态页验收（F-W009 状态展示与轮询 / F-W010 再点一些入口 /
/// F-W011 支付指引显隐与金额 / F-W015 取餐号 / F-W013 M1 开关）。
final _m1Config = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: false, // M1 口径：无呼叫入口
);

final _m2Config = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: true, // M2 口径：呼叫入口可见
);

TableSession _session() => const TableSession(
      tableToken: 'tt_x',
      tableCode: 't1',
      tableId: 't03',
      tableName: '3号桌',
      storeName: 'XX 饭店',
      storeAnnouncement: '',
      storeOpen: true,
    );

OrderItem _specItem() => const OrderItem(
      dishId: 'd1',
      skuId: 'd1-mid-large',
      name: '水煮鱼',
      specNames: ['中辣', '大份'],
      price: 6300,
      quantity: 2,
    );

Order _order(
  OrderStatus status, {
  String? rejectReason,
  bool takeaway = false,
  String? pickupNo,
  List<OrderItem>? items,
}) => Order(
      orderId: 'o1',
      status: status,
      diningType: takeaway ? DiningType.takeaway : DiningType.dineIn,
      totalFen: 12600,
      items: items ?? [_specItem()],
      createdAt: DateTime(2026, 11, 1),
      rejectReason: rejectReason,
      tableName: takeaway ? null : '3号桌',
      pickupNo: pickupNo,
    );

class _FixedSession extends SessionController {
  _FixedSession(this.value);

  final TableSession value;

  @override
  Future<TableSession> build(String tableCode) async => value;
}

/// 固定订单轮询器：跳过真实网络，直接返回给定订单（页面级行为聚焦展示）。
OrderPoller _fixedPoller(Order order) =>
    OrderPoller(fetcher: (_) async => order, interval: const Duration(seconds: 5))
      ..start('o1');

Future<void> _pumpStatus(
  WidgetTester tester,
  Order order, {
  AppConfig? config,
  OrderPoller? poller,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final fixed = poller ?? _fixedPoller(order);
  await tester.pumpWidget(ProviderScope(
    overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(config ?? _m1Config),
      sessionProvider.overrideWith(() => _FixedSession(_session())),
      orderPollerProvider.overrideWith((ref, orderId) {
        ref.onDispose(fixed.dispose);
        return fixed;
      }),
    ],
    child: const MaterialApp(home: OrderStatusPage(tableCode: 't1', orderId: 'o1')),
  ));
  await tester.pump(); // 触发 start 的微任务拉取与首帧重建
  await tester.pump(const Duration(milliseconds: 50));
}

void main() {
  testWidgets('待接单：状态文案 + 支付指引（金额与合计一致）+ 再点一些入口（F-W009/W010/W011）',
      (tester) async {
    await _pumpStatus(tester, _order(OrderStatus.pendingAccept));

    expect(find.text('等待商家接单'), findsOneWidget);
    expect(find.text('请向店员支付 / 到收银台支付'), findsOneWidget);
    expect(find.text('¥126'), findsNWidgets(3)); // 指引、明细小计与合计
    expect(find.text('再点一些'), findsOneWidget); // F-W010 入口
    // 堂食单无取餐号（F-W015）。
    expect(find.text('取餐号'), findsNothing);
  });

  testWidgets('制作中：状态文案更新，支付指引随状态淡出（F-W009/W011）', (tester) async {
    await _pumpStatus(tester, _order(OrderStatus.cooking));

    expect(find.text('商家正在制作'), findsOneWidget);
    expect(find.text('请向店员支付 / 到收银台支付'), findsNothing);
    expect(find.text('再点一些'), findsOneWidget);
  });

  testWidgets('已完成：祝您用餐愉快引导；终态轮询停止（F-W009）', (tester) async {
    final poller = _fixedPoller(_order(OrderStatus.completed));
    await _pumpStatus(tester, _order(OrderStatus.completed), poller: poller);

    expect(find.text('订单已完成，祝您用餐愉快'), findsOneWidget);
    expect(find.text('再点一些'), findsOneWidget); // 完成态引导加菜
    expect(poller.stopped, isTrue); // 终态停止轮询
  });

  testWidgets('已取消：展示拒单原因；原因缺失时通用文案兜底（F-W009）', (tester) async {
    await _pumpStatus(
      tester,
      _order(OrderStatus.cancelled, rejectReason: '菜品临时缺货'),
    );
    expect(find.text('拒单原因：菜品临时缺货'), findsOneWidget);
    expect(find.text('商家已取消订单'), findsOneWidget); // 状态标题
  });

  testWidgets('已取消且无原因：展示「商家已取消订单」通用文案（F-W009）', (tester) async {
    await _pumpStatus(tester, _order(OrderStatus.cancelled));
    expect(find.text('商家已取消订单'), findsNWidgets(2)); // 状态标题和原因兜底
  });

  testWidgets('M2 预留：pending_pay 按「待支付」展示（F-W009 状态机兼容）', (tester) async {
    await _pumpStatus(tester, _order(OrderStatus.pendingPay));
    expect(find.text('待支付'), findsOneWidget);
  });

  testWidgets('打包自取单：醒目取餐号 + 取餐指引，不显示桌台号（F-W015）', (tester) async {
    await _pumpStatus(
      tester,
      _order(OrderStatus.pendingAccept, takeaway: true, pickupNo: 'P-17'),
    );

    expect(find.text('取餐号'), findsOneWidget);
    expect(find.text('P-17'), findsOneWidget);
    expect(find.text('请到取餐口取餐'), findsOneWidget);
    expect(find.text('3号桌'), findsNothing); // 打包模式隐藏桌台展示
  });

  testWidgets('订单明细含规格文本，金额按规格价计算（F-W009/F-W014）', (tester) async {
    await _pumpStatus(tester, _order(OrderStatus.pendingAccept));

    expect(find.text('水煮鱼（中辣 / 大份）'), findsOneWidget);
    expect(find.text('×2'), findsOneWidget);
    expect(find.text('¥126'), findsNWidgets(3)); // 支付指引、小计与合计
  });

  testWidgets('M2 开启呼叫服务：状态页提供呼叫入口（F-W013）', (tester) async {
    await _pumpStatus(
      tester,
      _order(OrderStatus.pendingAccept),
      config: _m2Config,
    );
    expect(find.byType(FloatingActionButton), findsOneWidget);
  });
}

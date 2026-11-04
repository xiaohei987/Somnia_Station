import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/cart/cart_models.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';
import 'package:somnia_station_web/ui/pages/order_confirm_page.dart';

final _testConfig = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: false,
);

TableSession _session({bool open = true}) => TableSession(
      tableToken: 'tt_x',
      tableCode: 't1',
      tableId: 't03',
      tableName: '3号桌',
      storeName: 'XX 饭店',
      storeAnnouncement: '',
      storeOpen: open,
    );

CartLine _line(String id, {bool soldOut = false}) => CartLine(
      dishId: id,
      skuId: null,
      dishName: '菜品$id',
      specNames: const [],
      unitPrice: 1000,
      quantity: 1,
      soldOut: soldOut,
    );

class _FixedSession extends SessionController {
  _FixedSession(this.value);

  final TableSession value;

  @override
  Future<TableSession> build(String tableCode) async => value;
}

Future<void> _pumpConfirm(
  WidgetTester tester, {
  required List<CartLine> lines,
  bool storeOpen = true,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  await LocalStore(prefs).writeCart('t1', lines, DateTime.now());
  await tester.pumpWidget(ProviderScope(
    overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(_testConfig),
      sessionProvider.overrideWith(() => _FixedSession(_session(open: storeOpen))),
    ],
    child: const MaterialApp(home: OrderConfirmPage(tableCode: 't1')),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('正常购物车可提交；就餐人数越界被前端拦截（F-W007）', (tester) async {
    await _pumpConfirm(tester, lines: [_line('d1')]);

    final submit = find.widgetWithText(FilledButton, '提交订单');
    expect(tester.widget<FilledButton>(submit).onPressed, isNotNull);

    await tester.enterText(find.byType(TextField).first, '0');
    await tester.tap(submit);
    await tester.pumpAndSettle();

    expect(find.text('就餐人数需为 1–99 的整数'), findsOneWidget); // 校验拦截
  });

  testWidgets('购物车含售罄菜品 → 拦截提示并禁止提交（F-W006/F-W007）', (tester) async {
    await _pumpConfirm(tester, lines: [_line('d1'), _line('d2', soldOut: true)]);

    expect(find.text('购物车中含已售罄菜品，请返回购物车移除后再提交'), findsOneWidget);
    final submit = find.widgetWithText(FilledButton, '提交订单');
    expect(tester.widget<FilledButton>(submit).onPressed, isNull);
  });

  testWidgets('门店未营业 → 拦截提示并禁止提交（F-W001/F-W007）', (tester) async {
    await _pumpConfirm(tester, lines: [_line('d1')], storeOpen: false);

    expect(find.text('门店未营业，暂时无法下单'), findsOneWidget);
    final submit = find.widgetWithText(FilledButton, '提交订单');
    expect(tester.widget<FilledButton>(submit).onPressed, isNull);
  });

  testWidgets('M2 用餐方式选择：默认堂食，打包自取隐藏就餐人数（F-W015）', (tester) async {
    await _pumpConfirm(tester, lines: [_line('d1')]);

    expect(find.text('堂食'), findsOneWidget);
    expect(find.text('打包自取'), findsOneWidget);
    expect(find.text('就餐人数'), findsOneWidget);

    await tester.tap(find.text('打包自取'));
    await tester.pumpAndSettle();
    expect(find.text('就餐人数'), findsNothing); // 打包单不要求人数
  });

  testWidgets('备注前端限流 200 字，超出部分不进入输入（F-W007）', (tester) async {
    await _pumpConfirm(tester, lines: [_line('d1')]);

    final noteField = find.byType(TextField).last; // 备注输入框（人数在前）
    final over250 = '长' * 250;
    await tester.enterText(noteField, over250);
    await tester.pumpAndSettle();

    // maxLength=200：实际保留 200 字（前端限流生效）。
    final controller =
        tester.widget<TextField>(noteField).controller!;
    expect(controller.text.length, 200);
  });

  testWidgets('M1 口径（FLAG_TAKEAWAY=false）：不渲染用餐方式选择（F-W015）', (tester) async {
    final m1Config = AppConfig(
      baseUrl: '',
      pollInterval: const Duration(seconds: 5),
      enableTakeaway: false,
      enableCallService: false,
    );
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    await LocalStore(prefs).writeCart('t1', [_line('d1')], DateTime.now());
    await tester.pumpWidget(ProviderScope(
      overrides: [
        sharedPrefsProvider.overrideWithValue(prefs),
        appConfigProvider.overrideWithValue(m1Config),
        sessionProvider
            .overrideWith(() => _FixedSession(_session())),
      ],
      child: const MaterialApp(home: OrderConfirmPage(tableCode: 't1')),
    ));
    await tester.pumpAndSettle();

    // M1 不出现「堂食 / 打包自取」字样，避免顾客误选不可用能力。
    expect(find.text('堂食'), findsNothing);
    expect(find.text('打包自取'), findsNothing);
    expect(find.text('就餐人数'), findsOneWidget); // 堂食流程照常
  });

  testWidgets('多规格明细：展示规格文本，金额按规格价计算（F-W007/F-W014）', (tester) async {
    final specLine = CartLine(
      dishId: 'd1',
      skuId: 'd1-mid-large',
      dishName: '水煮鱼',
      specNames: const ['中辣', '大份'],
      unitPrice: 6300,
      quantity: 2,
      soldOut: false,
    );
    await _pumpConfirm(tester, lines: [specLine]);

    expect(find.text('水煮鱼（中辣 / 大份）'), findsOneWidget); // 规格文本
    expect(find.text('¥126'), findsNWidgets(2)); // 小计与合计一致（6300×2）
    expect(find.text('共 2 份'), findsOneWidget);
  });
}

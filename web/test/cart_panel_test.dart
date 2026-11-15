import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/cart/cart_controller.dart';
import 'package:somnia_station_web/features/cart/cart_models.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/ui/widgets/cart_panel.dart';

/// 购物车面板验收（F-W006）：逐项增减 / 移除（数量 1 点 −）/ 一键清空二次确认 /
/// 售罄行标注且禁止增加 / 不同规格分行展示规格文本与规格价（F-W014）。
Dish _dish(String id, String name) => Dish(
      id: id,
      name: name,
      price: 5800,
      image: '',
      description: '',
      monthlySales: null,
      status: 'on',
      specs: null,
      skus: null,
    );

Future<ProviderContainer> _pumpPanel(
  WidgetTester tester, {
  required List<CartLine> lines,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  // 预写购物车到同一 prefs 实例：cartProvider 构建时从 LocalStore 恢复。
  await LocalStore(prefs).writeCart('t1', lines, DateTime.now());
  final container = ProviderContainer(overrides: [
    sharedPrefsProvider.overrideWithValue(prefs),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: const MaterialApp(home: Scaffold(body: CartPanel(tableCode: 't1'))),
  ));
  await tester.pumpAndSettle();
  return container;
}

void main() {
  testWidgets('面板逐项展示与增减：+ 加 1、− 减 1（F-W006）', (tester) async {
    final dish = _dish('d1', '水煮鱼');
    final container = await _pumpPanel(
      tester,
      lines: [CartLine.fromDish(dish, null, quantity: 2)],
    );

    expect(find.text('水煮鱼'), findsOneWidget);
    expect(find.text('共 2 份'), findsOneWidget);

    await tester.tap(find.byIcon(Icons.add));
    await tester.pump();
    expect(container.read(cartProvider('t1')).lines.single.quantity, 3);

    await tester.tap(find.byIcon(Icons.remove));
    await tester.pump();
    expect(container.read(cartProvider('t1')).lines.single.quantity, 2);
  });

  testWidgets('数量为 1 时点 − 移除该项（F-W006）', (tester) async {
    final dish = _dish('d1', '水煮鱼');
    final container =
        await _pumpPanel(tester, lines: [CartLine.fromDish(dish, null)]);

    await tester.tap(find.byIcon(Icons.remove));
    await tester.pump();
    expect(container.read(cartProvider('t1')).isEmpty, isTrue);
    // 回到空态。
    expect(find.text('购物车是空的'), findsOneWidget);
  });

  testWidgets('一键清空需二次确认；确认后回空态（F-W006）', (tester) async {
    final dish = _dish('d1', '水煮鱼');
    final container =
        await _pumpPanel(tester, lines: [CartLine.fromDish(dish, null)]);

    await tester.tap(find.text('清空'));
    await tester.pumpAndSettle();
    expect(find.text('确定清空全部已选菜品吗？'), findsOneWidget); // 二次确认

    // 取消 → 不清空。
    await tester.tap(find.widgetWithText(TextButton, '取消'));
    await tester.pumpAndSettle();
    expect(container.read(cartProvider('t1')).isEmpty, isFalse);

    // 再次确认清空。
    await tester.tap(find.text('清空'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, '清空'));
    await tester.pump();
    expect(container.read(cartProvider('t1')).isEmpty, isTrue);
    expect(find.text('购物车是空的'), findsOneWidget);
  });

  testWidgets('不同规格分行：规格文本与规格价独立展示（F-W006/F-W014）', (tester) async {
    final dish = _dish('d1', '水煮鱼');
    const large = CartLine(dishId: 'd1', skuId: 'd1-large',
        dishName: '水煮鱼', specNames: ['中辣', '大份'], unitPrice: 6300, quantity: 1);
    final container = await _pumpPanel(
      tester,
      lines: [CartLine.fromDish(dish, null), large],
    );

    expect(container.read(cartProvider('t1')).lines.length, 2);
    expect(find.text('水煮鱼'), findsOneWidget); // 无规格行
    expect(find.text('水煮鱼（中辣 / 大份）'), findsOneWidget);
    expect(find.text('¥58'), findsOneWidget); // 基准价
    expect(find.text('¥63'), findsOneWidget); // 规格实际单价
    expect(find.text('共 2 份'), findsOneWidget);
  });

  testWidgets('售罄行：标注「已售罄」且 + 禁用、− 仍可移除（F-W006）', (tester) async {
    final soldLine = CartLine.fromDish(
      Dish(
        id: 'd1',
        name: '水煮鱼',
        price: 5800,
        image: '',
        description: '',
        monthlySales: null,
        status: 'soldout',
        specs: null,
        skus: null,
      ),
      null,
    );
    final container = await _pumpPanel(tester, lines: [soldLine]);

    expect(find.text('¥58 · 不可售或规格失效，请移除重选'), findsOneWidget);

    // + 禁用：数量不变。
    await tester.tap(find.byIcon(Icons.add));
    await tester.pump();
    expect(container.read(cartProvider('t1')).lines.single.quantity, 1);

    // − 仍可移除。
    await tester.tap(find.byIcon(Icons.remove));
    await tester.pump();
    expect(container.read(cartProvider('t1')).isEmpty, isTrue);
  });
}


import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/cart/cart_controller.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/ui/widgets/dish_card.dart';

Dish _dish(String id, {String status = 'on'}) => Dish(
      id: id,
      name: '菜品$id',
      price: 500,
      image: '',
      description: '',
      monthlySales: 10,
      status: status,
      specs: null,
      skus: null,
    );

Future<ProviderContainer> _pumpCard(
  WidgetTester tester, {
  required Dish dish,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(overrides: [
    sharedPrefsProvider.overrideWithValue(prefs),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
      home: Scaffold(
        body: DishCard(
          tableCode: 't1',
          dish: dish,
          onAdd: () =>
              container.read(cartProvider('t1').notifier).add(dish, null),
          onOpenDetail: () {},
        ),
      ),
    ),
  ));
  return container;
}

void main() {
  testWidgets('卡片步进器：加购后显示 − 数量 +，加减联动，减到 0 回加购按钮',
      (tester) async {
    final dish = _dish('d1');
    final container = await _pumpCard(tester, dish: dish);

    // 初始：无数量 → 「+」按钮
    expect(find.byKey(const ValueKey('add_d1')), findsOneWidget);
    expect(find.byKey(const ValueKey('inc_d1')), findsNothing);

    // 加购 1 件（模拟面板回调）→ 显示步进器 1
    container.read(cartProvider('t1').notifier).add(dish, null);
    await tester.pump();
    expect(find.byKey(const ValueKey('inc_d1')), findsOneWidget);
    expect(find.text('1'), findsOneWidget);

    // 「+」→ 2
    await tester.tap(find.byKey(const ValueKey('inc_d1')));
    await tester.pump();
    expect(find.text('2'), findsOneWidget);

    // 「−」→ 1 → 「−」→ 0 回到「+」
    await tester.tap(find.byKey(const ValueKey('dec_d1')));
    await tester.pump();
    expect(find.text('1'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('dec_d1')));
    await tester.pump();
    expect(find.byKey(const ValueKey('add_d1')), findsOneWidget);
    expect(find.byKey(const ValueKey('inc_d1')), findsNothing);
  });

  testWidgets('售罄且已在购物车的菜品：步进器可减不可加（F-W006）', (tester) async {
    final dish = _dish('d1');
    final container = await _pumpCard(tester, dish: dish);
    final notifier = container.read(cartProvider('t1').notifier);

    notifier.add(dish, null);
    // 菜品变售罄（模拟菜单刷新联动）
    notifier.syncWithMenu(MenuData(
      categories: const [],
      dishById: {
        'd1': Dish(
          id: 'd1', name: '菜品d1', price: 500, image: '',
          description: '', monthlySales: 10, status: 'soldout',
          specs: null, skus: null,
        ),
      },
    ));
    await tester.pump();

    final inc = tester.widget<GestureDetector>(
      find.byKey(const ValueKey('inc_d1')),
    );
    expect(inc.onTap, isNull); // 售罄禁止增加
    final dec = tester.widget<GestureDetector>(
      find.byKey(const ValueKey('dec_d1')),
    );
    expect(dec.onTap, isNotNull); // 仍可移除

    await tester.tap(find.byKey(const ValueKey('dec_d1')));
    await tester.pump();
    expect(container.read(cartProvider('t1')).isEmpty, isTrue);
  });
}

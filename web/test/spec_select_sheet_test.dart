import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/ui/widgets/spec_select_sheet.dart';

Dish _multiSpecDish() {
  final specs = [
    SpecGroup(
      groupId: 'sg01',
      name: '辣度',
      required: true,
      options: const [
        SpecOption(id: 'op01', name: '不辣', priceDelta: 0),
        SpecOption(id: 'op02', name: '中辣', priceDelta: 0),
      ],
    ),
    SpecGroup(
      groupId: 'sg02',
      name: '份量',
      required: true,
      options: const [
        SpecOption(id: 'op03', name: '小份', priceDelta: 0),
        SpecOption(id: 'op04', name: '大份', priceDelta: 500),
      ],
    ),
  ];
  final skus = [
    Sku(skuId: 'd1-bland-small', optionIds: const ['op01', 'op03'], price: 5800),
    Sku(skuId: 'd1-mid-small', optionIds: const ['op02', 'op03'], price: 5800),
    Sku(skuId: 'd1-mid-large', optionIds: const ['op02', 'op04'], price: 6300),
  ];
  return Dish(
    id: 'd1',
    name: '水煮鱼',
    price: 5800,
    image: '',
    description: '',
    monthlySales: null,
    status: 'on',
    specs: specs,
    skus: skus,
  );
}

Future<void> _pumpSheet(
  WidgetTester tester, {
  required void Function(Sku sku) onAdd,
}) async {
  await tester.pumpWidget(MaterialApp(
    home: Scaffold(
      body: SpecSelectSheet(dish: _multiSpecDish(), onAdd: onAdd),
    ),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('可取消选择以切换不兼容的规格组合', (tester) async {
    await _pumpSheet(tester, onAdd: (_) {});
    await tester.tap(find.text('不辣'));
    await tester.pump();
    await tester.tap(find.text('小份'));
    await tester.pump();
    await tester.tap(find.text('不辣'));
    await tester.pump();
    await tester.tap(find.text('中辣'));
    await tester.pump();
    await tester.tap(find.text('大份（+¥5）'));
    await tester.pump();
    expect(find.text('¥63'), findsOneWidget);
  });
  testWidgets('必选规格未选完时禁止加购（F-W014）', (tester) async {
    Sku? added;
    await _pumpSheet(tester, onAdd: (sku) => added = sku);

    final button = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '请先选择辣度、份量'),
    );
    expect(button.onPressed, isNull);
    expect(added, isNull);
  });

  testWidgets('选择差价实时计价；全部选定后可加购并回传 sku（F-W014）', (tester) async {
    Sku? added;
    await _pumpSheet(tester, onAdd: (sku) => added = sku);

    await tester.tap(find.text('中辣'));
    await tester.pump();
    await tester.tap(find.text('大份（+¥5）'));
    await tester.pump();

    // 实际单价 = 5800 + 500 = 6300 分。
    expect(find.text('¥63'), findsOneWidget);

    final button = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '加入购物车'),
    );
    expect(button.onPressed, isNotNull);
    await tester.tap(find.widgetWithText(FilledButton, '加入购物车'));
    expect(added!.skuId, 'd1-mid-large');
  });

  testWidgets('不可售组合置灰不可选：不辣 + 大份 无 sku（F-W014）', (tester) async {
    Sku? added;
    await _pumpSheet(tester, onAdd: (sku) => added = sku);

    await tester.tap(find.text('不辣'));
    await tester.pump();

    final largeChip = tester.widget<ChoiceChip>(
      find.ancestor(
        of: find.text('大份（+¥5）'),
        matching: find.byType(ChoiceChip),
      ),
    );
    expect(largeChip.onSelected, isNull); // 组合不可售 → 置灰禁选

    // 已选「不辣 + 小份」为可售组合。
    await tester.tap(find.text('小份'));
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, '加入购物车'));
    expect(added!.skuId, 'd1-bland-small');
  });
}

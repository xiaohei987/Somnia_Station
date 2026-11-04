import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/features/cart/cart_controller.dart';
import 'package:somnia_station_web/features/menu/menu_providers.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';
import 'package:somnia_station_web/ui/pages/dish_detail_page.dart';

/// 菜品详情页验收（F-W005：字段展示 / 直接加购返回 / 售罄禁加购 /
/// 描述为空不留白 / F-W014 多规格入口）。
final _testConfig = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: false,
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

Dish _dish({
  String status = 'on',
  String description = '麻辣鲜香，配菜丰富',
  List<SpecGroup>? specs,
  List<Sku>? skus,
}) =>
    Dish(
      id: 'd1',
      name: '水煮鱼',
      price: 5800,
      image: '',
      description: description,
      monthlySales: 321,
      status: status,
      specs: specs,
      skus: skus,
    );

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
    Sku(skuId: 'd1-mid-small', optionIds: const ['op02', 'op03'], price: 5800),
    Sku(skuId: 'd1-mid-large', optionIds: const ['op02', 'op04'], price: 6300),
  ];
  return _dish(specs: specs, skus: skus);
}

class _FixedSession extends SessionController {
  _FixedSession(this.value);

  final TableSession value;

  @override
  Future<TableSession> build(String tableCode) async => value;
}

class _FixedMenu extends MenuDataController {
  _FixedMenu(this.value);

  final MenuData value;

  @override
  Future<MenuData> build(String tableCode) async => value;
}

ProviderContainer? _containerRef;

/// 详情页是路由子页：包一层「入口页 → push 详情」，使加购后的 pop 有处可回。
Future<void> _pumpDetail(
  WidgetTester tester, {
  required Dish dish,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(overrides: [
    sharedPrefsProvider.overrideWithValue(prefs),
    appConfigProvider.overrideWithValue(_testConfig),
    sessionProvider.overrideWith(() => _FixedSession(_session())),
    menuProvider.overrideWith(() => _FixedMenu(MenuData(
          categories: const [],
          dishById: {'d1': dish},
        ))),
  ]);
  _containerRef = container;
  addTearDown(container.dispose);

  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
      home: Builder(
        builder: (context) => Center(
          child: FilledButton(
            onPressed: () => Navigator.of(context).push(MaterialPageRoute(
                builder: (_) =>
                    DishDetailPage(tableCode: 't1', dishId: 'd1'))),
            child: const Text('进入详情'),
          ),
        ),
      ),
    ),
  ));
  await tester.tap(find.text('进入详情'));
  await tester.pumpAndSettle();
}

void main() {
  tearDown(() => _containerRef = null);

  testWidgets('详情展示：大图区、名称、价格、描述、月销（F-W005）', (tester) async {
    await _pumpDetail(tester, dish: _dish());

    expect(find.text('水煮鱼'), findsOneWidget);
    expect(find.text('¥58'), findsOneWidget); // 5800 分 → ¥58
    expect(find.text('月销 321'), findsOneWidget);
    expect(find.text('麻辣鲜香，配菜丰富'), findsOneWidget);
    expect(find.byType(Hero), findsOneWidget); // 顶部大图区
    expect(find.text('加入购物车'), findsOneWidget);
  });

  testWidgets('描述为空时该区块不展示，不留空白占位（F-W005）', (tester) async {
    await _pumpDetail(tester, dish: _dish(description: ''));
    expect(find.text('麻辣鲜香，配菜丰富'), findsNothing);
  });

  testWidgets('无规格菜品：详情页直接加购成功并返回菜单页（F-W005）', (tester) async {
    await _pumpDetail(tester, dish: _dish());

    await tester.tap(find.widgetWithText(FilledButton, '加入购物车'));
    await tester.pump(); // toast + pop 动画
    await tester.pump(const Duration(milliseconds: 400));

    // 购物车已写入 1 件（F-W005 → F-W006）。
    final cart = _containerRef!.read(cartProvider('t1'));
    expect(cart.lines.single.dishId, 'd1');
    expect(cart.lines.single.quantity, 1);
    // 提示 toast 已出现（已加入购物车）。
    expect(find.textContaining('已加入购物车'), findsOneWidget);
    // pop 回到入口页（F-W005：加购成功返回）。
    expect(find.text('进入详情'), findsOneWidget);
  });

  testWidgets('已售罄：按钮置灰为「已售罄」，点击只提示不加入（F-W005）', (tester) async {
    await _pumpDetail(tester, dish: _dish(status: 'soldout'));

    final button =
        tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(button.onPressed, isNotNull); // 可点击（点击给出提示而非加购）
    expect(find.text('已售罄'), findsWidgets); // 徽标 + 按钮文案

    await tester.tap(find.byType(FilledButton).last);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(find.textContaining('该菜品已售罄'), findsOneWidget);
    expect(_containerRef!.read(cartProvider('t1')).isEmpty, isTrue);
    // 未发生 pop：仍停留在详情页。
    expect(find.text('水煮鱼'), findsOneWidget);
  });

  testWidgets('多规格菜品：详情页先弹规格面板再完成加购（F-W005/F-W014）', (tester) async {
    await _pumpDetail(tester, dish: _multiSpecDish());

    expect(find.text('选择规格加入购物车'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, '选择规格加入购物车'));
    await tester.pumpAndSettle();

    // 面板弹出：展示规格组与基准价，必选未完成时按钮置灰。
    expect(find.text('辣度'), findsOneWidget);
    expect(find.text('份量'), findsOneWidget);
    final confirm = find.widgetWithText(FilledButton, '请先选择辣度、份量');
    expect(confirm, findsOneWidget);

    // 选完全部必选组后可加购（差价实时计价 5800+500=6300 → ¥63）。
    await tester.tap(find.text('中辣'));
    await tester.pump();
    await tester.tap(find.text('大份（+¥5）'));
    await tester.pump();
    expect(find.text('¥63'), findsOneWidget);

    await tester.tap(find.widgetWithText(FilledButton, '加入购物车'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));

    final cart = _containerRef!.read(cartProvider('t1'));
    expect(cart.lines.single.skuId, 'd1-mid-large');
    expect(cart.lines.single.unitPrice, 6300);
  });
}

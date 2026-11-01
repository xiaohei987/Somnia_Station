import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/features/menu/menu_providers.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';
import 'package:somnia_station_web/ui/pages/menu_page.dart';

final _testConfig = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: false, // 测试聚焦菜单渲染
);

TableSession _session() => const TableSession(
      tableToken: 'tt_x',
      tableCode: 't1',
      tableId: 't03',
      tableName: '3号桌',
      storeName: 'XX 饭店',
      storeAnnouncement: '今日新品',
      storeOpen: true,
    );

MenuData _menu() => MenuData(
      categories: [
        MenuCategory(id: 'c01', name: '热菜', sort: 1, dishes: [
          Dish(
            id: 'd1001', name: '水煮鱼', price: 5800, image: '',
            description: '麻辣鲜香', monthlySales: 321, status: 'on',
            specs: null, skus: null,
          ),
        ]),
        MenuCategory(id: 'c02', name: '凉菜', sort: 2, dishes: [
          Dish(
            id: 'd1008', name: '酸梅汤', price: 800, image: '',
            description: '', monthlySales: 402, status: 'soldout',
            specs: null, skus: null,
          ),
        ]),
      ],
      dishById: {},
    );

/// 固定值控制器（Riverpod 2.x 的 Notifier 覆盖需提供实例）。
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

Future<void> _pumpMenu(WidgetTester tester) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  await tester.pumpWidget(ProviderScope(
    overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(_testConfig),
      sessionProvider.overrideWith(() => _FixedSession(_session())),
      menuProvider.overrideWith(() => _FixedMenu(_menu())),
    ],
    child: const MaterialApp(home: MenuPage(tableCode: 't1')),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('菜单页渲染分类与菜品；售罄置灰标注；价格整数分格式化（F-W002/F-W003）',
      (tester) async {
    await _pumpMenu(tester);

    expect(find.text('XX 饭店 · 3号桌'), findsOneWidget); // 门店名来自接口（F-W001）
    expect(find.text('热菜'), findsWidgets); // 分类导航 + 列表头
    expect(find.text('凉菜'), findsWidgets);
    expect(find.text('水煮鱼'), findsOneWidget);
    expect(find.text('¥58'), findsOneWidget);
    expect(find.text('月销 321'), findsOneWidget);
    expect(find.text('售罄'), findsOneWidget); // 售罄标注
  });

  testWidgets('售罄菜品「+」为禁用态，不可加购（F-W003）', (tester) async {
    await _pumpMenu(tester);

    final add = tester.widget<GestureDetector>(
      find.byKey(const ValueKey('add_d1008')),
    );
    expect(add.onTap, isNull); // 售罄「+」禁用（卡片其余区域仍可进详情）
    expect(find.text('购物车是空的'), findsOneWidget); // 购物车仍为空
  });

  testWidgets('搜索命中与空态文案（F-W004）', (tester) async {
    await _pumpMenu(tester);

    await tester.enterText(find.byType(TextField), '水煮');
    await tester.pump(const Duration(milliseconds: 350)); // 去抖 300ms
    await tester.pumpAndSettle();
    expect(find.text('水煮鱼'), findsOneWidget);

    await tester.enterText(find.byType(TextField), '不存在的菜');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(find.text('没有找到相关菜品，换个关键词试试'), findsOneWidget);
  });
}

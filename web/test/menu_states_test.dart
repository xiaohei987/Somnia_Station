import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/features/menu/menu_providers.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';
import 'package:somnia_station_web/ui/pages/dish_detail_page.dart';
import 'package:somnia_station_web/ui/pages/menu_page.dart';
import 'package:somnia_station_web/ui/widgets/dish_card.dart';

/// 菜单页边界态与入口验收：
/// F-W002 空菜单空态 / 加载骨架不白屏；F-W004 清空关键词恢复完整视图、
/// 进详情返回保留搜索状态；F-W003 点击卡片进详情；F-W001 停用桌台错误页重试入口
/// 在 menu_page_test 中已有覆盖，此处补 F-W013 M1 开关（无呼叫入口）。
final _m1Config = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: false,
  enableCallService: false, // M1 口径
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
      storeAnnouncement: '今日新品',
      storeOpen: true,
    );

MenuData _menu() => MenuData(
      categories: [
        MenuCategory(id: 'c01', name: '热菜', sort: 1, dishes: [
          Dish(
            id: 'd1001',
            name: '水煮鱼',
            price: 5800,
            image: '',
            description: '麻辣鲜香',
            monthlySales: 321,
            status: 'on',
            specs: null,
            skus: null,
          ),
        ]),
        MenuCategory(id: 'c02', name: '凉菜', sort: 2, dishes: [
          Dish(
            id: 'd1008',
            name: '酸梅汤',
            price: 800,
            image: '',
            description: '',
            monthlySales: 402,
            status: 'soldout',
            specs: null,
            skus: null,
          ),
        ]),
      ],
      dishById: {},
    );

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

Future<ProviderContainer> _pumpMenu(
  WidgetTester tester, {
  MenuData? menu,
  AppConfig? config,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(overrides: [
    sharedPrefsProvider.overrideWithValue(prefs),
    appConfigProvider.overrideWithValue(config ?? _m1Config),
    sessionProvider.overrideWith(() => _FixedSession(_session())),
    menuProvider.overrideWith(
        () => _FixedMenu(menu ?? _menu())),
  ]);
  addTearDown(container.dispose);
  // 最小路由：/t/{tableCode} 菜单页 + 详情子页（还原 context.push 的真实跳转路径）。
  final router = GoRouter(
    initialLocation: '/t/t1',
    routes: [
      GoRoute(
        path: '/t/:tableCode',
        builder: (_, state) =>
            MenuPage(tableCode: state.pathParameters['tableCode']!),
        routes: [
          GoRoute(
            path: 'dish/:dishId',
            builder: (_, state) => DishDetailPage(
              tableCode: state.pathParameters['tableCode']!,
              dishId: state.pathParameters['dishId']!,
            ),
          ),
        ],
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp.router(routerConfig: router),
  ));
  await tester.pumpAndSettle();
  return container;
}

void main() {
  testWidgets('菜单为空：展示空态文案，不报错不白屏（F-W002）', (tester) async {
    await _pumpMenu(
      tester,
      menu: const MenuData(categories: [], dishById: {}),
    );
    expect(find.text('菜单准备中，敬请期待'), findsOneWidget);
  });

  testWidgets('清空搜索词：恢复完整分类菜单视图（F-W004）', (tester) async {
    await _pumpMenu(tester);

    // 进入搜索态（命中一项）。
    await tester.enterText(find.byType(TextField), '水煮');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(find.byType(DishCard), findsOneWidget);

    // 清空 → 完整视图恢复（两个分类的卡片均可见）。
    await tester.enterText(find.byType(TextField), '');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(find.text('热菜'), findsWidgets);
    expect(find.text('酸梅汤'), findsOneWidget);
    expect(find.byType(DishCard), findsNWidgets(2));
  });

  testWidgets('搜索状态进入详情返回后，搜索词与结果保留（F-W004）', (tester) async {
    await _pumpMenu(tester);

    await tester.enterText(find.byType(TextField), '水煮');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();

    // 点击卡片（非「+」区域）进详情。
    await tester.tap(find.text('水煮鱼'));
    await tester.pumpAndSettle();
    expect(find.text('加入购物车'), findsOneWidget); // 详情页

    // 返回菜单页。
    await tester.pageBack();
    await tester.pumpAndSettle();

    // 搜索词与结果仍保留。
    expect(find.byType(TextField), findsOneWidget);
    expect(find.text('水煮鱼'), findsOneWidget);
    expect(find.byType(DishCard), findsOneWidget);
  });

  testWidgets('M1 开关：呼叫服务入口不渲染（F-W013 / 配置口径）', (tester) async {
    await _pumpMenu(tester, config: _m1Config);
    expect(find.byType(FloatingActionButton), findsNothing);
  });

  testWidgets('M2 开关：菜单页提供呼叫服务入口（F-W013）', (tester) async {
    await _pumpMenu(tester, config: _m2Config);
    expect(find.byType(FloatingActionButton), findsOneWidget);
  });
}

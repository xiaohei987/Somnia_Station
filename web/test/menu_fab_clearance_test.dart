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

// 呼叫服务悬浮球浮在菜品列表右下角。2026-12-19 之前列表底部没有留白，滚到底后
// 最后一张卡片的「+」压在悬浮球下面点不到（测试文档 004 BUG-04）。
// 其他菜单页测试都关着呼叫服务，这里专门把它打开。
final _config = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: true,
);

const _session = TableSession(
  tableToken: 'tt_x',
  tableCode: 't1',
  tableId: 't03',
  tableName: '3号桌',
  storeName: 'XX 饭店',
  storeAnnouncement: '',
  storeOpen: true,
);

// 12 道菜让列表可滚动，最后一张是 d12。
MenuData _menu() => MenuData(
      categories: [
        MenuCategory(id: 'c01', name: '热菜', sort: 1, dishes: [
          for (var i = 1; i <= 12; i++)
            Dish(
              id: 'd$i',
              name: '菜品$i',
              price: 1000 + i,
              image: '',
              description: '',
              monthlySales: i,
              status: 'on',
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

Future<void> _pumpMenu(WidgetTester tester, {String search = ''}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  await tester.pumpWidget(ProviderScope(
    overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(_config),
      sessionProvider.overrideWith(() => _FixedSession(_session)),
      menuProvider.overrideWith(() => _FixedMenu(_menu())),
      menuSearchProvider.overrideWith((ref) => search),
    ],
    child: const MaterialApp(home: MenuPage(tableCode: 't1')),
  ));
  await tester.pumpAndSettle();
}

/// 滚到页面里最后一个 ListView（分类模式的右侧菜品列表 / 搜索结果列表）的底部。
Future<void> _scrollToEnd(WidgetTester tester) async {
  final position = tester
      .state<ScrollableState>(find.descendant(
          of: find.byType(ListView).last, matching: find.byType(Scrollable)))
      .position;
  position.jumpTo(position.maxScrollExtent);
  await tester.pumpAndSettle();
}

/// 滚到底后末尾卡片的「+」不与悬浮球重叠，并且点得到（加购后「+」换成步进器）。
Future<void> _expectLastAddReachable(WidgetTester tester) async {
  await _scrollToEnd(tester);
  final addButton = find.byKey(const ValueKey('add_d12'));
  expect(addButton, findsOneWidget);
  expect(
    tester
        .getRect(addButton)
        .overlaps(tester.getRect(find.byType(FloatingActionButton))),
    isFalse,
  );

  await tester.tap(addButton);
  await tester.pumpAndSettle();
  expect(find.byKey(const ValueKey('dec_d12')), findsOneWidget);
}

void main() {
  testWidgets('开启呼叫服务时，分类列表滚到底后最后一张菜品的「+」不被悬浮球遮挡，点得到',
      (tester) async {
    await _pumpMenu(tester);
    await _expectLastAddReachable(tester);
  });

  testWidgets('开启呼叫服务时，搜索结果滚到底后最后一张菜品的「+」不被悬浮球遮挡，点得到',
      (tester) async {
    await _pumpMenu(tester, search: '菜品');
    expect(find.byKey(const ValueKey('add_d1')), findsOneWidget);
    await _expectLastAddReachable(tester);
  });
}

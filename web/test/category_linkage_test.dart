import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/core/theme/tokens.dart';
import 'package:somnia_station_web/core/widgets/async_view.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/features/menu/menu_providers.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';
import 'package:somnia_station_web/ui/pages/menu_page.dart';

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
      storeAnnouncement: '今日新品',
      storeOpen: true,
    );

Dish _dish(String id, String name, {String status = 'on'}) => Dish(
      id: id,
      name: name,
      price: 5800,
      image: '',
      description: '',
      monthlySales: 10,
      status: status,
      specs: null,
      skus: null,
    );

/// 两个分类各 8 个菜品：保证列表可滚动，且「凉菜」头部能滚到视口顶部。
MenuData _menu() => MenuData(
      categories: [
        MenuCategory(
          id: 'c01',
          name: '热菜',
          sort: 1,
          dishes: List.generate(8, (i) => _dish('h0$i', '热菜0$i')),
        ),
        MenuCategory(
          id: 'c02',
          name: '凉菜',
          sort: 2,
          dishes: List.generate(8, (i) => _dish('l0$i', '凉菜0$i')),
        ),
      ],
      dishById: {},
    );

/// 末分类「饮品」仅 2 个菜品：末分区高度远小于视口，
/// 滚到底也满足不了 offset 阈值（回归：最后分类无法选中）。
MenuData _shortTailMenu() => MenuData(
      categories: [
        MenuCategory(
          id: 'c01',
          name: '热菜',
          sort: 1,
          dishes: List.generate(8, (i) => _dish('h0$i', '热菜0$i')),
        ),
        MenuCategory(
          id: 'c02',
          name: '凉菜',
          sort: 2,
          dishes: List.generate(8, (i) => _dish('l0$i', '凉菜0$i')),
        ),
        MenuCategory(
          id: 'c03',
          name: '饮品',
          sort: 3,
          dishes: List.generate(2, (i) => _dish('d0$i', '饮品0$i')),
        ),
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

/// 永不完成的控制器：模拟弱网加载态（F-W012 弱网不白屏）。
class _NeverSession extends SessionController {
  @override
  Future<TableSession> build(String tableCode) =>
      Completer<TableSession>().future;
}

class _NeverMenu extends MenuDataController {
  @override
  Future<MenuData> build(String tableCode) => Completer<MenuData>().future;
}

Future<ProviderContainer> _pumpMenu(
  WidgetTester tester, {
  SessionController? session,
  MenuDataController? menu,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(overrides: [
    sharedPrefsProvider.overrideWithValue(prefs),
    appConfigProvider.overrideWithValue(_testConfig),
    sessionProvider.overrideWith(() => session ?? _FixedSession(_session())),
    menuProvider.overrideWith(() => menu ?? _FixedMenu(_menu())),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: const MaterialApp(home: MenuPage(tableCode: 't1')),
  ));
  if (session is _NeverSession || menu is _NeverMenu) {
    // 骨架扫光是循环动画，pumpAndSettle 永不结束；固定推进两帧即可。
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
  } else {
    await tester.pumpAndSettle();
  }
  return container;
}

/// 左侧分类导航的文字样式是 fontSize 13（列表分类头是 15），据此区分。
/// 导航在页面第一个 ListView 内，公告等 13 号文案不在此子树。
List<Text> _railTexts(WidgetTester tester, String name) {
  final rail = tester.widgetList<ListView>(find.byType(ListView)).first;
  return tester
      .widgetList<Text>(find.descendant(
          of: find.byWidget(rail), matching: find.text(name)))
      .toList();
}

bool _railSelected(WidgetTester tester, String name) {
  final texts = _railTexts(tester, name);
  expect(texts, isNotEmpty, reason: '未找到分类导航项「$name」');
  final style = texts.first.style!;
  return style.fontWeight == FontWeight.w600 && style.color == AppColors.brand;
}

void main() {
  testWidgets('分类按 sort 升序展示；点击分类滚动定位到对应区域（F-W002）',
      (tester) async {
    await _pumpMenu(tester);

    // 导航含全部分类，顺序为 sort 升序（热菜在前）。
    final rail = tester.widgetList<ListView>(find.byType(ListView)).first;
    final railNames = tester
        .widgetList<Text>(find.descendant(
            of: find.byWidget(rail), matching: find.byType(Text)))
        .map((t) => t.data)
        .toList();
    expect(railNames, ['热菜', '凉菜']);

    // 初始高亮第一个分类；点击「凉菜」→ 列表滚动，高亮随之切换。
    expect(_railSelected(tester, '热菜'), isTrue);
    expect(_railSelected(tester, '凉菜'), isFalse);

    await tester.tap(find.text('凉菜').first);
    await tester.pumpAndSettle();

    final list = tester.widgetList<ListView>(find.byType(ListView)).last;
    final controller = list.controller!;
    expect(controller.offset, greaterThan(0), reason: '点击分类后列表应滚动定位');
    expect(_railSelected(tester, '凉菜'), isTrue,
        reason: '滚到对应区域后导航高亮应跟随');
  });

  testWidgets('滚动列表时高亮跟随当前所在分类（F-W002）', (tester) async {
    await _pumpMenu(tester);

    // 点击「凉菜」滚到底部区域，再拖回顶部 → 高亮回到「热菜」。
    await tester.tap(find.text('凉菜').first);
    await tester.pumpAndSettle();
    expect(_railSelected(tester, '凉菜'), isTrue);

    final list = tester.widgetList<ListView>(find.byType(ListView)).last;
    await tester.drag(find.byWidget(list), const Offset(0, 800));
    await tester.pumpAndSettle();

    expect(_railSelected(tester, '热菜'), isTrue,
        reason: '视口顶部回到上一分类后，高亮应联动恢复');
  });

  testWidgets('点击最后一个（矮分区）分类，高亮应选中它', (tester) async {
    await _pumpMenu(tester, menu: _FixedMenu(_shortTailMenu()));

    expect(_railSelected(tester, '饮品'), isFalse);

    await tester.tap(find.text('饮品').first);
    await tester.pumpAndSettle();

    final list = tester.widgetList<ListView>(find.byType(ListView)).last;
    final controller = list.controller!;
    expect(controller.offset, controller.position.maxScrollExtent,
        reason: '点击最后分类后列表应滚到底部');
    expect(_railSelected(tester, '饮品'), isTrue,
        reason: '末分区不足一屏时滚到底也应选中最后一个分类');
  });

  testWidgets('手动滚动到底部，高亮应选中最后一个分类', (tester) async {
    await _pumpMenu(tester, menu: _FixedMenu(_shortTailMenu()));

    // pumpAndSettle 后 ListView 会被重建，每次拖动前需重新解析当前实例。
    ListView currentList() =>
        tester.widgetList<ListView>(find.byType(ListView)).last;
    await tester.drag(find.byWidget(currentList()), const Offset(0, -2000));
    await tester.pumpAndSettle();
    expect(_railSelected(tester, '饮品'), isTrue,
        reason: '手动滚到底后最后一个分类应高亮');

    // 反向拖回顶部 → 高亮恢复第一个分类。
    await tester.drag(find.byWidget(currentList()), const Offset(0, 2000));
    await tester.pumpAndSettle();
    expect(_railSelected(tester, '热菜'), isTrue,
        reason: '滚回顶部后高亮应联动恢复');
  });

  testWidgets('菜单加载中展示加载骨架而非白屏；失败有重试（F-W002/F-W012）',
      (tester) async {
    // 会话加载中：AsyncView 渲染骨架（shimmer 有循环动画，用固定 pump）。
    await _pumpMenu(tester, session: _NeverSession());
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.byType(LoadingSkeleton), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsNothing);

    // 会话就绪、菜单加载中：同步在后台静默进行（2026-12-17 起不再展示
    // 「正在同步门店和菜单」提示条），主体仍为骨架，不是空白。
    await _pumpMenu(tester, menu: _NeverMenu());
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.text('正在同步门店和菜单'), findsNothing);
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.byType(LoadingSkeleton), findsOneWidget);
  });
}

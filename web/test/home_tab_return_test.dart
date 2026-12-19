import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/ui/pages/app_shell.dart';
import 'package:somnia_station_web/ui/pages/home_tab.dart';

// 子页「再点一些」回主页点单页签（001 的 BUG-03）。2026-12-17 的修复只覆盖了
// 「带 ?tab= 进主壳、再回 ?tab=0」的路径：底栏切页签不改 URL，从「订单」页签进的子页
// 回到主壳时 initialTab 没有变化，页签停在「订单」（004 BUG-05）。
// app_shell_tab_test.dart 只测主壳自身的 initialTab 变化，这里补上真实路由下的复现。
void main() {
  testWidgets('从「订单」页签进入子页，「再点一些」回主页点单页签；连续两次都生效',
      (tester) async {
    final container = await _container();
    final router = _router();
    addTearDown(router.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp.router(routerConfig: router),
    ));
    // 模拟接口每个请求延迟 250ms，骨架屏没有动画，pumpAndSettle 不会自己等到。
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();
    expect(_selectedIndex(tester), 0);

    for (var round = 1; round <= 2; round++) {
      // 底栏切到「订单」页签：不改地址。
      await tester.tap(find.text('订单'));
      await tester.pumpAndSettle();
      expect(_selectedIndex(tester), 2);
      expect(_location(router), round == 1 ? '/t/t-01' : '/t/t-01?tab=0');

      // 进入订单状态页子页，点「再点一些」。
      unawaited(router.push<void>('/t/t-01/order/o$round'));
      await tester.pumpAndSettle();
      expect(find.text('再点一些'), findsOneWidget);
      await tester.tap(find.text('再点一些'));
      await tester.pumpAndSettle();

      expect(find.text('再点一些'), findsNothing);
      expect(_location(router), '/t/t-01?tab=0');
      expect(_selectedIndex(tester), 0, reason: '第 $round 次「再点一些」应回主页页签');
    }

    // 系统返回（子页出栈）不算回主页：仍停在「订单」页签。
    await tester.tap(find.text('订单'));
    await tester.pumpAndSettle();
    unawaited(router.push<void>('/t/t-01/order/o3'));
    await tester.pumpAndSettle();
    router.pop();
    await tester.pumpAndSettle();
    expect(_selectedIndex(tester), 2, reason: '返回应停留在订单页签');

    await tester.pump(const Duration(milliseconds: 300)); // 等模拟接口的请求返回
    await tester.pumpWidget(const SizedBox.shrink()); // 结束主壳的同步定时器
  });
}

Future<ProviderContainer> _container() async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(overrides: [
    sharedPrefsProvider.overrideWithValue(prefs),
    appConfigProvider.overrideWithValue(const AppConfig(
        baseUrl: '',
        pollInterval: Duration(seconds: 5),
        enableTakeaway: false,
        enableCallService: false,
        forceMock: true)),
  ]);
  addTearDown(container.dispose);
  // 越过「选择用餐方式」页。
  await container.read(localStoreProvider).writeDiningMode('t-01', 'dine_in');
  return container;
}

/// 与 router.dart 的 `/t/:tableCode` 及其子路由同形；子页用占位页，
/// 「再点一些」走与真实子页相同的 goHome。
GoRouter _router() => GoRouter(
      initialLocation: '/t/t-01',
      routes: [
        GoRoute(
          path: '/t/:tableCode',
          builder: (_, state) => AppShell(
            tableCode: state.pathParameters['tableCode'],
            initialTab:
                int.tryParse(state.uri.queryParameters['tab'] ?? '') ?? 0,
          ),
          routes: [
            GoRoute(
              path: 'order/:orderId',
              builder: (context, state) => Scaffold(
                appBar: AppBar(title: const Text('订单进度')),
                body: Center(
                  child: TextButton(
                    onPressed: () =>
                        goHome(context, state.pathParameters['tableCode']!),
                    child: const Text('再点一些'),
                  ),
                ),
              ),
            ),
          ],
        ),
      ],
    );

int _selectedIndex(WidgetTester tester) =>
    tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex;

String _location(GoRouter router) =>
    router.routerDelegate.currentConfiguration.uri.toString();

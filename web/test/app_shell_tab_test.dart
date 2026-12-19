import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/ui/pages/app_shell.dart';

/// BUG-03 回归：深链 `?tab=` 指定落点页签。
/// 再点一些 / 主页按钮返回 `/t/{code}?tab=0` 时应落到主页（点单）Tab，
/// 不再停留在上次的订单 Tab；同实例 initialTab 变化也要生效。
void main() {
  testWidgets('initialTab=2 落订单 Tab；同实例改为 0 落主页 Tab（BUG-03）',
      (tester) async {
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
    await container
        .read(localStoreProvider)
        .writeDiningMode('t-01', 'dine_in');

    int selectedIndex(WidgetTester t) => tester
        .widget<NavigationBar>(find.byType(NavigationBar))
        .selectedIndex;

    // 深链 ?tab=2 → 订单 Tab。
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
          home: AppShell(tableCode: 't-01', initialTab: 2)),
    ));
    await tester.pumpAndSettle();
    expect(selectedIndex(tester), 2, reason: '?tab=2 应落在订单 Tab');

    // 同一实例收到 initialTab=0（再点一些返回）→ 主页（点单）Tab。
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
          home: AppShell(tableCode: 't-01', initialTab: 0)),
    ));
    await tester.pumpAndSettle();
    expect(selectedIndex(tester), 0,
        reason: '再点一些应回主页 Tab，而非停留在订单 Tab');

    await tester.pumpWidget(const SizedBox.shrink());
  });
}

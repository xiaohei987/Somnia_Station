import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/service_call/service_call.dart';
import 'package:somnia_station_web/ui/pages/app_shell.dart';

// 呼叫服务的冷却是共享的（serviceCallProvider 的 cooldownUntil）：在菜单页悬浮按钮呼叫后，
// 「餐桌号」页按钮应接着显示剩余秒数。2026-12-19 之前它只按本页发起的呼叫倒计时，
// 悬浮按钮呼叫后整段冷却都显示「呼叫冷却中（0 s）」（004 BUG-06）。
class _Cooling extends ServiceCallController {
  @override
  ServiceCallState build(String tableCode) => ServiceCallState(
      cooldownUntil: DateTime.now().add(const Duration(seconds: 60)));

  /// 冷却结束。
  void expire() => state = const ServiceCallState(cooldownUntil: null);
}

void main() {
  testWidgets('悬浮按钮发起呼叫后，「餐桌号」页按钮显示剩余秒数、不可点，冷却结束恢复',
      (tester) async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final container = ProviderContainer(overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(const AppConfig(
          baseUrl: '',
          pollInterval: Duration(seconds: 5),
          enableTakeaway: false,
          enableCallService: true,
          forceMock: true)),
      // 家族 Notifier 按整个家族覆盖；本测试只用到 t-01。
      serviceCallProvider.overrideWith(_Cooling.new),
    ]);
    addTearDown(container.dispose);
    await container.read(localStoreProvider).writeDiningMode('t-01', 'dine_in');

    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: const MaterialApp(home: AppShell(tableCode: 't-01')),
    ));
    // 模拟接口每个请求延迟 250ms，骨架屏没有动画，pumpAndSettle 不会自己等到。
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();

    // 主页悬浮按钮与「餐桌号」页按钮都在倒计时（剩余秒数按真实时间算，取 59–60）。
    expect(find.textContaining(RegExp(r'^(59|60) s$')), findsOneWidget);
    await tester.tap(find.text('餐桌号'));
    await tester.pumpAndSettle();
    final coolingLabel = find.textContaining('呼叫冷却中');
    expect(
      tester.widget<Text>(coolingLabel).data,
      matches(RegExp(r'呼叫冷却中（(59|60) s）')),
    );
    expect(_callButton(tester).onPressed, isNull, reason: '冷却中不可点');

    // 冷却结束：文案恢复、可点。
    (container.read(serviceCallProvider('t-01').notifier) as _Cooling).expire();
    await tester.pumpAndSettle();
    expect(find.text('呼叫服务员'), findsOneWidget);
    expect(_callButton(tester).onPressed, isNotNull);

    await tester.pumpWidget(const SizedBox.shrink()); // 结束主壳的同步定时器
  });
}

FilledButton _callButton(WidgetTester tester) => tester.widget<FilledButton>(
      find.ancestor(
        of: find.textContaining('呼叫'),
        matching: find.byWidgetPredicate((w) => w is FilledButton),
      ),
    );

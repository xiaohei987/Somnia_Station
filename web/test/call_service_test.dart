import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/errors.dart';
import 'package:somnia_station_web/core/network/session_manager.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/service_call/service_call.dart';
import 'package:somnia_station_web/ui/widgets/call_service_button.dart';

/// 呼叫服务验收（F-W013）：点击呼叫成功 → 冷却 60s；冷却期内按钮置灰
/// （前端拦截）；绕过前端调用仍被服务端 1007 拦截（兜底）。
const _mockConfig = AppConfig(
  baseUrl: '',
  pollInterval: Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: true,
  forceMock: true, // ADR-0004：mock 仅在显式开启时启用（旧语义 baseUrl 空 = mock 已废除）
);

Future<ProviderContainer> _setup(String tableCode) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(overrides: [
    appConfigProvider.overrideWithValue(_mockConfig),
    sharedPrefsProvider.overrideWithValue(prefs),
  ]);
  addTearDown(container.dispose);
  // 先建立桌台会话（呼叫请求依赖 tableToken）。
  await container.read(sessionManagerProvider).ensure(tableCode);
  return container;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('呼叫成功：toast 已通知 + 进入 60s 冷却（F-W013）', () async {
    final container = await _setup('t-01');

    final seconds =
        await container.read(serviceCallProvider('t-01').notifier).call();
    expect(seconds, 60); // 服务端下发冷却时长（mock 默认 1 分钟）
    expect(container.read(serviceCallProvider('t-01')).cooling, isTrue);
  });

  test('冷却期内再次呼叫 → 服务端 1007 兜底拦截，message 明确（F-W013）', () async {
    final container = await _setup('t-02');
    final notifier = container.read(serviceCallProvider('t-02').notifier);

    await notifier.call(); // 第一次成功
    Object? caught;
    try {
      await notifier.call(); // 冷却期内绕过前端再呼
    } catch (e) {
      caught = e;
    }
    expect(errorCodeOf(caught!), 1007);
    expect(describeError(caught), '呼叫太频繁，请稍后再试');
    // 冷却状态仍在（按钮保持置灰）。
    expect(container.read(serviceCallProvider('t-02')).cooling, isTrue);
  });

  testWidgets('冷却期内按钮置灰展示剩余秒数，不可点击（F-W013）', (tester) async {
    final container = (await tester.runAsync(() => _setup('t-03')))!;

    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: const MaterialApp(
        home: Scaffold(
          floatingActionButton: CallServiceButton(tableCode: 't-03'),
        ),
      ),
    ));
    await tester.pump();
    expect(find.text('呼叫服务'), findsOneWidget);

    // 呼叫成功 → 冷却态：按钮文案切换为剩余秒数，onPressed 为 null。
    await tester.tap(find.byType(FloatingActionButton));
    await tester.pump(); // 请求（mock 250ms 延迟）
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pump();

    final fab = tester.widget<FloatingActionButton>(
      find.byType(FloatingActionButton),
    );
    expect(fab.onPressed, isNull); // 冷却期禁点
    expect(find.text('60 s'), findsOneWidget);
    expect(find.text('已通知服务员'), findsOneWidget); // toast
  });
}

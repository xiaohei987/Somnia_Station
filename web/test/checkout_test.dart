import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/network/session_manager.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/service_call/checkout.dart';

const _mockConfig = AppConfig(
  baseUrl: '',
  pollInterval: Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: true,
  forceMock: true, // ADR-0004：mock 仅在显式开启时启用（旧语义 baseUrl 空 = mock 已废除）
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('结账流程：请求后标记已通知；失败回退可重试（mock 契约 kind=bill）',
      () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final container = ProviderContainer(overrides: [
      appConfigProvider.overrideWithValue(_mockConfig),
      sharedPrefsProvider.overrideWithValue(prefs),
    ]);
    addTearDown(container.dispose);

    // 先建立桌台会话（结账请求依赖 tableToken）。
    final manager = SessionManager(LocalStore(prefs), _mockConfig);
    await manager.ensure('t-01');

    final controller = container.read(checkoutProvider('t-01').notifier);
    expect(container.read(checkoutProvider('t-01')).idle, isTrue);

    await controller.request();
    expect(container.read(checkoutProvider('t-01')).notified, isTrue);

    // 已通知后重复请求为 no-op（按钮禁用的逻辑基础）。
    await controller.request();
    expect(container.read(checkoutProvider('t-01')).notified, isTrue);
  });

  test('未建立会话时结账请求失败并回退到 idle（可重试）', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final container = ProviderContainer(overrides: [
      appConfigProvider.overrideWithValue(_mockConfig),
      sharedPrefsProvider.overrideWithValue(prefs),
    ]);
    addTearDown(container.dispose);

    final controller = container.read(checkoutProvider('t-x').notifier);
    await expectLater(controller.request(), throwsA(isA<Object>()));
    expect(container.read(checkoutProvider('t-x')).idle, isTrue);
  });
}

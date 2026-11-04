import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/features/session/dining_mode.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('M1 禁用打包时忽略历史打包选择并使用堂食', () async {
    SharedPreferences.setMockInitialValues({'mode_t-04': 'takeaway'});
    final prefs = await SharedPreferences.getInstance();
    final container = ProviderContainer(overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(const AppConfig(
        baseUrl: '', pollInterval: Duration(seconds: 5),
        enableTakeaway: false, enableCallService: false,
      )),
    ]);
    addTearDown(container.dispose);
    expect(container.read(diningModeProvider('t-04')), DiningMode.dineIn);
    expect(container.read(diningModeProvider('t-05')), DiningMode.dineIn);
  });

  test('用餐方式持久化与 provider 恢复（堂食/打包对话框，2026-11-02）', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final store = LocalStore(prefs);

    // 未选择过 → null（触发进入对话框）。
    final c1 = ProviderContainer(overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
    ]);
    addTearDown(c1.dispose);
    expect(c1.read(diningModeProvider('t-04')), isNull);

    // 选择打包自取并持久化。
    await store.writeDiningMode('t-04', 'takeaway');

    // 新会话（模拟刷新/重进）恢复为打包，不再弹对话框。
    final c2 = ProviderContainer(overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
    ]);
    addTearDown(c2.dispose);
    expect(c2.read(diningModeProvider('t-04')), DiningMode.takeaway);

    // 其他桌台互不影响。
    expect(c2.read(diningModeProvider('t-05')), isNull);
  });
}

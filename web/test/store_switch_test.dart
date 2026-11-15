import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/network/session_manager.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/ui/pages/app_shell.dart';

void main() {
  testWidgets('同一页面实例切桌并切回时重新选择正确会话', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final container = ProviderContainer(overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(const AppConfig(baseUrl:'', pollInterval:Duration(seconds:5), enableTakeaway:false, enableCallService:false, forceMock:true)),
    ]);
    addTearDown(container.dispose);
    Future<void> show(String code) async {
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container, child: MaterialApp(home: AppShell(tableCode:code)),
      ));
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(container.read(sessionManagerProvider).current?.tableCode, code);
    }
    await show('t-01');
    await show('t-02');
    await show('t-01');
    await tester.pumpWidget(const SizedBox.shrink());
  });
}

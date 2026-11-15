import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/errors.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';
import 'package:somnia_station_web/ui/pages/menu_page.dart';

final _testConfig = AppConfig(
  baseUrl: '',
  pollInterval: const Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: false,
);

/// 抛业务错误 / 网络错误的会话控制器（可统计 build 次数验证重试）。
class _FailingSession extends SessionController {
  _FailingSession(this.error);

  final Object error;
  static int builds = 0;

  @override
  Future<TableSession> build(String tableCode) async {
    builds++;
    // ignore: only_throw_errors
    throw error;
  }
}

Future<void> _pumpWithRouter(WidgetTester tester, Object sessionError) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final router = GoRouter(
    initialLocation: '/t/t1',
    routes: [
      GoRoute(
        path: '/',
        builder: (_, _) => const Scaffold(body: Center(child: Text('扫码引导'))),
      ),
      GoRoute(
        path: '/t/:code',
        builder: (_, _) => MenuPage(tableCode: 't1'),
      ),
    ],
  );
  await tester.pumpWidget(UncontrolledProviderScope(
    container: ProviderContainer(overrides: [
      sharedPrefsProvider.overrideWithValue(prefs),
      appConfigProvider.overrideWithValue(_testConfig),
      sessionProvider.overrideWith(() => _FailingSession(sessionError)),
    ]),
    child: MaterialApp.router(routerConfig: router),
  ));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
}

void main() {
  setUp(() => _FailingSession.builds = 0);

  testWidgets('桌台码无效（404x）：友好错误页展示原因并提供「重新扫码」（F-W001）',
      (tester) async {
    await _pumpWithRouter(
        tester, AppApiException(code: 4041, message: '桌台码无效，请重新扫码'));

    // 服务端 message 透传，按钮为「重新扫码」，不是白屏/裸报错。
    expect(find.text('桌台码无效，请重新扫码'), findsOneWidget);
    expect(find.text('重新扫码'), findsOneWidget);

    // 点击重新扫码 → 回到根路径扫码引导页。
    await tester.tap(find.text('重新扫码'));
    await tester.pumpAndSettle();
    expect(find.text('扫码引导'), findsOneWidget);
  });

  testWidgets('会话建立网络失败：统一提示 + 重试入口，重试重新发起请求（F-W012）',
      (tester) async {
    await _pumpWithRouter(tester, DioException(
      requestOptions: RequestOptions(path: '/api/v1/sessions'),
      type: DioExceptionType.connectionError,
      error: 'offline',
    ));

    // 网络错误用统一文案（不暴露技术细节），页面级错误态带「重试」。
    expect(find.text('门店信息未同步：网络开小差了，请检查网络后重试'), findsOneWidget);
    expect(find.text('重试'), findsOneWidget);
    expect(_FailingSession.builds, 1);

    // 点击重试 → 会话 Provider 失效并重新请求（build 计数增加），仍为错误态而非白屏。
    await tester.tap(find.text('重试'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(_FailingSession.builds, 2);
    expect(find.text('门店信息未同步：网络开小差了，请检查网络后重试'), findsOneWidget);
  });
}

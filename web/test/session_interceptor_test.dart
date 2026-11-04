import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/errors.dart';
import 'package:somnia_station_web/core/network/api_client.dart';
import 'package:somnia_station_web/core/network/session_interceptor.dart';
import 'package:somnia_station_web/core/network/session_manager.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/session/session_models.dart';

/// 计数适配器：按 Authorization 头决定返回，记录请求数。
class CountingAdapter implements HttpClientAdapter {
  int requests = 0;
  final Map<String, dynamic> Function(String? token) respond;
  final int Function(Map<String, dynamic> body)? statusFor;

  CountingAdapter(this.respond, {this.statusFor});

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests++;
    final auth = options.headers['Authorization'] as String?;
    final token = auth?.startsWith('Bearer ') == true ? auth!.substring(7) : null;
    final body = respond(token);
    return ResponseBody.fromString(
      jsonEncode(body),
      statusFor?.call(body) ?? 200,
      headers: {Headers.contentTypeHeader: [Headers.jsonContentType]},
    );
  }

  @override
  void close({bool force = false}) {}
}

const _testConfig = AppConfig(
  baseUrl: '',
  pollInterval: Duration(seconds: 5),
  enableTakeaway: false,
  enableCallService: false,
);

Map<String, dynamic> sessionEnvelope(String token) => {
      'code': 0,
      'message': 'ok',
      'data': {
        'tableToken': token,
        'table': {'id': 't03', 'name': '3号桌'},
        'store': {'name': 'XX 饭店', 'announcement': '', 'open': true},
      },
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<(SessionManager, LocalStore)> makeManager({
    String? cachedToken,
    required CountingAdapter sessionAdapter,
  }) async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final store = LocalStore(prefs);
    if (cachedToken != null) {
      await store.writeSession(TableSession(
        tableToken: cachedToken,
        tableCode: 't1',
        tableId: 't03',
        tableName: '3号桌',
        storeName: 'XX 饭店',
        storeAnnouncement: '',
        storeOpen: true,
      ));
    }
    // 会话重建请求通道注入计数适配器。
    final sessionDio = Dio()..httpClientAdapter = sessionAdapter;
    final manager = SessionManager(store, _testConfig, dio: sessionDio);
    return (manager, store);
  }

  test('401x → 自动重建会话并重放原请求恰一次（ADR-0003 D3）', () async {
    final (manager, store) =
        await makeManager(cachedToken: 'tt_old', sessionAdapter: CountingAdapter((_) => sessionEnvelope('tt_fresh')));

    // 业务请求：旧 token 401x，新 token 成功。
    final mainAdapter = CountingAdapter((token) => token == 'tt_fresh'
        ? {'code': 0, 'message': 'ok', 'data': {'hello': 'world'}}
        : {'code': 4010, 'message': '会话已失效', 'data': null});
    final dio = Dio()..httpClientAdapter = mainAdapter;
    dio.interceptors.addAll([
      EnvelopeInterceptor(),
      AuthInterceptor(sessionManager: manager, dio: dio),
    ]);

    await manager.ensure('t1');
    expect(manager.current!.tableToken, 'tt_old');

    final res = await dio.get<dynamic>('/api/v1/x');
    expect((res.data as Map)['hello'], 'world');

    // 重放恰一次：业务请求共 2 次（旧 + 重放），重建会话 1 次。
    expect(mainAdapter.requests, 2);
    expect(store.readSession('t1')!.tableToken, 'tt_fresh'); // 持久化更新
  });

  test('重放后仍 401x → 不再重试，向上抛出（防循环重试）', () async {
    final (manager, _) =
        await makeManager(cachedToken: 'tt_old', sessionAdapter: CountingAdapter((_) => sessionEnvelope('tt_fresh')));

    // 一切 token 都 401x。
    final mainAdapter = CountingAdapter(
        (token) => {'code': 4010, 'message': '会话已失效', 'data': null});
    final dio = Dio()..httpClientAdapter = mainAdapter;
    dio.interceptors.addAll([
      EnvelopeInterceptor(),
      AuthInterceptor(sessionManager: manager, dio: dio),
    ]);

    await manager.ensure('t1');
    await expectLater(
      dio.get<dynamic>('/api/v1/x'),
      throwsA(isA<DioException>().having(
          (e) => e.error, 'error', isA<AppApiException>())),
    );
    expect(mainAdapter.requests, 2); // 原请求 + 重放一次，无第三次
  });

  test('真实后端 HTTP 401 业务信封触发会话重建，409 保留业务错误', () async {
    final (manager, _) = await makeManager(
      cachedToken: 'tt_old',
      sessionAdapter: CountingAdapter((_) => sessionEnvelope('tt_fresh')),
    );
    final adapter = CountingAdapter(
      (token) => token == 'tt_fresh'
          ? {'code': 1001, 'message': '菜品已售罄', 'data': null}
          : {'code': 4011, 'message': '会话已过期', 'data': null},
      statusFor: (body) => body['code'] == 4011 ? 401 : 409,
    );
    final dio = Dio()..httpClientAdapter = adapter;
    dio.interceptors.addAll([
      EnvelopeInterceptor(),
      AuthInterceptor(sessionManager: manager, dio: dio),
    ]);
    await manager.ensure('t1');
    try {
      await dio.get<dynamic>('/api/v1/x');
      fail('应抛出业务错误');
    } catch (error) {
      expect(errorCodeOf(error), 1001);
      expect(describeError(error), '菜品已售罄');
    }
    expect(adapter.requests, 2);
  });
}

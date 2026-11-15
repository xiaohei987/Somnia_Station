import 'dart:convert';
import 'dart:async';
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

class DeferredAdapter implements HttpClientAdapter {
  final pending = <Completer<ResponseBody>>[];
  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<Uint8List>? requestStream, Future<void>? cancelFuture) {
    final completer = Completer<ResponseBody>();
    pending.add(completer);
    return completer.future;
  }
  @override
  void close({bool force = false}) {}
}

/// 模拟连接层失败（断网 / 超时），未产生任何 HTTP 响应。
class FailingAdapter implements HttpClientAdapter {
  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) {
    throw DioException(
      requestOptions: options,
      type: DioExceptionType.connectionError,
      error: Exception('连接失败'),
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

  test('恢复会话时刷新门店状态并保留 token', () async {
    var open = false;
    final adapter = CountingAdapter((_) => {
      'code': 0, 'message': 'ok', 'data': {
        'table': {'id': 't03', 'name': '3号桌'},
        'store': {'name': 'XX 饭店', 'announcement': '', 'open': open},
      },
    });
    final (manager, store) = await makeManager(cachedToken: 'tt_old', sessionAdapter: adapter);
    expect((await manager.ensure('t1')).storeOpen, isFalse);
    open = true;
    final refreshed = await manager.ensure('t1');
    expect(refreshed.storeOpen, isTrue);
    expect(refreshed.tableToken, 'tt_old');
    expect(store.readSession('t1')!.storeOpen, isTrue);
  });

  test('切桌再切回时迟到的旧会话响应不能覆盖最新桌名', () async {
    SharedPreferences.setMockInitialValues({});
    final store = LocalStore(await SharedPreferences.getInstance());
    for (final code in ['t1', 't2']) {
      await store.writeSession(TableSession(tableToken:'token-$code', tableCode:code, tableId:code,
          tableName:'旧桌名', storeName:'门店', storeAnnouncement:'', storeOpen:true));
    }
    final adapter = DeferredAdapter();
    final manager = SessionManager(store, _testConfig, dio: Dio()..httpClientAdapter = adapter);
    final first = manager.ensure('t1');
    final second = manager.ensure('t2');
    final third = manager.ensure('t1');
    while (adapter.pending.length < 3) {
      await Future<void>.delayed(const Duration(milliseconds: 1));
    }
    ResponseBody context(String name) => ResponseBody.fromString(jsonEncode({
      'code':0, 'message':'ok', 'data': {
        'table': {'id':'t1', 'name':name},
        'store': {'name':'门店', 'announcement':'', 'open':true},
      },
    }), 200, headers: {Headers.contentTypeHeader:[Headers.jsonContentType]});
    adapter.pending[2].complete(context('新桌名'));
    await third;
    adapter.pending[1].complete(context('其他桌'));
    await second;
    adapter.pending[0].complete(context('过期桌名'));
    await first;
    expect(manager.current!.tableName, '新桌名');
    expect(store.readSession('t1')!.tableName, '新桌名');
  });

  test('桌台切换后旧页面请求不能使用新桌台凭据', () async {
    final (manager, _) = await makeManager(
      cachedToken: 'tt_old', sessionAdapter: CountingAdapter((_) => sessionEnvelope('tt_old')));
    await manager.ensure('t1');
    final adapter = CountingAdapter((_) => {'code': 0, 'message': 'ok', 'data': {}});
    final dio = Dio()..httpClientAdapter = adapter;
    dio.interceptors.add(AuthInterceptor(sessionManager: manager, dio: dio));
    await expectLater(dio.get<dynamic>('/api/v1/menu', options: Options(extra: {'tableCode': 'other'})), throwsA(isA<DioException>()));
    expect(adapter.requests, 0);
  });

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

  test('ApiEnvelope：非信封响应标记 5001，业务错误缺 message 兜底「请求失败」', () {
    final options = RequestOptions(path: '/x');
    // FastAPI 默认错误体 / 网关错误页：无 code 字段 → 非信封哨兵码。
    final notEnvelope = Response(
        requestOptions: options, data: {'detail': 'Not Found'}, statusCode: 404);
    expect(
        () => ApiEnvelope.unwrap(notEnvelope),
        throwsA(isA<AppApiException>()
            .having((e) => e.code, 'code', ApiEnvelope.nonEnvelopeCode)));

    // 正常信封但缺 message：仍是业务错误，兜底文案不变。
    final noMessage = Response(
        requestOptions: options, data: {'code': 1006, 'data': null}, statusCode: 409);
    expect(
        () => ApiEnvelope.unwrap(noMessage),
        throwsA(isA<AppApiException>()
            .having((e) => e.code, 'code', 1006)
            .having((e) => e.message, 'message', '请求失败')));
  });

  test('刷新接口返回非信封响应（如后端进程未升级 404）→ 回退缓存会话', () async {
    final (manager, store) = await makeManager(
      cachedToken: 'tt_old',
      sessionAdapter: CountingAdapter((_) => {'detail': 'Not Found'},
          statusFor: (_) => 404),
    );
    final session = await manager.ensure('t1');
    expect(session.tableToken, 'tt_old');
    expect(session.tableCode, 't1');
    expect(manager.current!.tableCode, 't1');
    expect(store.readSession('t1')!.tableToken, 'tt_old'); // 缓存未被破坏
  });

  test('刷新网络失败 → 回退缓存会话', () async {
    SharedPreferences.setMockInitialValues({});
    final store = LocalStore(await SharedPreferences.getInstance());
    await store.writeSession(TableSession(
      tableToken: 'tt_old',
      tableCode: 't1',
      tableId: 't03',
      tableName: '3号桌',
      storeName: 'XX 饭店',
      storeAnnouncement: '',
      storeOpen: true,
    ));
    final sessionDio = Dio()..httpClientAdapter = FailingAdapter();
    final manager = SessionManager(store, _testConfig, dio: sessionDio);
    final session = await manager.ensure('t1');
    expect(session.tableToken, 'tt_old');
    expect(session.storeOpen, isTrue);
  });

  test('刷新返回业务错误（桌台停用）→ 仍向上抛出，不静默回退', () async {
    final (manager, _) = await makeManager(
      cachedToken: 'tt_old',
      sessionAdapter: CountingAdapter(
          (_) => {'code': 1003, 'message': '该桌台已停用，请联系商家', 'data': null},
          statusFor: (_) => 409),
    );
    await expectLater(
      manager.ensure('t1'),
      throwsA(isA<AppApiException>()
          .having((e) => e.code, 'code', 1003)
          .having((e) => e.message, 'message', '该桌台已停用，请联系商家')),
    );
  });
}

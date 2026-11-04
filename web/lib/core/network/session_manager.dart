import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../features/session/session_models.dart';
import '../config/app_config.dart';
import '../storage/local_store.dart';
import '../mock/mock_adapter.dart';
import 'api_client.dart';

/// 桌台会话管理（ADR-0003）：
/// - 持有当前会话（拦截器读取 token）；
/// - `ensure`：本地有会话直接恢复，否则 POST /sessions 新建；
/// - `rebuild`：401x 时重建会话（并发去重），供拦截器重放原请求。
class SessionManager {
  /// [dio] 供测试注入（替代内部自建的会话请求 Dio）。
  SessionManager(this._store, AppConfig config, {Dio? dio}) {
    if (dio != null) {
      _dio = dio;
    } else {
      final built = Dio(BaseOptions(
        baseUrl: config.baseUrl,
        connectTimeout: const Duration(seconds: 10),
        receiveTimeout: const Duration(seconds: 15),
        headers: {'Content-Type': Headers.jsonContentType},
        // 会话接口的业务错误也可能使用非 2xx HTTP 状态。
        validateStatus: (_) => true,
      ));
      if (config.enableMock) {
        built.httpClientAdapter = MockAdapter();
      }
      _dio = built;
    }
  }

  final LocalStore _store;
  late final Dio _dio;

  TableSession? _active;
  String? _selectedCode;
  final Map<String, Future<TableSession>> _creating = {};

  /// 当前会话（可能为 null：尚未进入任何桌台）。
  TableSession? get current => _active;

  /// 确保指定桌台的会话存在：内存 → 本地缓存 → 新建。
  Future<TableSession> ensure(String tableCode) {
    _selectedCode = tableCode;
    if (_active?.tableCode == tableCode) return Future.value(_active);
    _active = null;
    final cached = _store.readSession(tableCode);
    if (cached != null) {
      _active = cached;
      return Future.value(cached);
    }
    return _create(tableCode);
  }

  /// 401x 重建会话（ADR-0003 D3）；并发调用共享同一在途请求。
  Future<TableSession> rebuild() {
    final active = _active;
    if (active == null) {
      return Future.error(StateError('无当前桌台会话，无法重建'));
    }
    return _create(active.tableCode, previousToken: active.tableToken);
  }

  Future<TableSession> _create(String tableCode, {String? previousToken}) {
    // 去重：同一 tableCode 的并发创建/重建共享一次请求。
    final inFlight = _creating[tableCode];
    if (inFlight != null) return inFlight;
    final task = _createUncached(tableCode, previousToken: previousToken);
    _creating[tableCode] = task;
    return task.whenComplete(() => _creating.remove(tableCode));
  }

  Future<TableSession> _createUncached(String tableCode, {String? previousToken}) async {
    final res = await _dio.post<dynamic>('/api/v1/sessions', data: {
      'tableCode': tableCode,
      'deviceInfo': {'ua': 'flutter-web'},
      if (previousToken != null) 'previousToken': previousToken,
    });
    final data = ApiEnvelope.unwrap(res);
    final session = TableSession.fromJson(
      <String, dynamic>{...(data as Map).cast<String, dynamic>(), 'tableCode': tableCode},
    );
    if (_selectedCode == tableCode) _active = session;
    await _store.writeSession(session);
    return session;
  }
}

final sessionManagerProvider =
    Provider<SessionManager>((ref) => SessionManager(ref.watch(localStoreProvider), ref.watch(appConfigProvider)));

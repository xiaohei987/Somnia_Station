import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../features/session/session_models.dart';
import '../errors.dart';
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
  int _selectionEpoch = 0;
  final Map<String, Future<TableSession>> _creating = {};
  final Map<String, Future<TableSession>> _refreshing = {};

  /// 当前会话（可能为 null：尚未进入任何桌台）。
  TableSession? get current => _active;

  /// 确保指定桌台的会话存在：内存 → 本地缓存 → 新建。
  Future<TableSession> ensure(String tableCode) {
    if (_selectedCode != tableCode) {
      _selectedCode = tableCode;
      _selectionEpoch++;
    }
    if (_active?.tableCode == tableCode) return _refreshInfo(_active!);
    _active = null;
    final cached = _store.readSession(tableCode);
    if (cached != null) {
      _active = cached;
      return _refreshInfo(cached);
    }
    return _create(tableCode);
  }

  /// 用会话而不是二维码读取实时桌台信息，换码不影响已有会话。
  Future<TableSession> _refreshInfo(TableSession session) {
    final epoch = _selectionEpoch;
    final key = '$epoch|${session.tableCode}|${session.tableToken}';
    final existing = _refreshing[key];
    if (existing != null) return existing;
    final task = _refreshInfoUncached(session, epoch);
    _refreshing[key] = task;
    return task.whenComplete(() => _refreshing.remove(key));
  }

  Future<TableSession> _refreshInfoUncached(TableSession session, int epoch) async {
    AppApiException? business;
    try {
      final response = await _dio.get<dynamic>(
        '/api/v1/session-context',
        options: Options(headers: {'Authorization': 'Bearer ${session.tableToken}'}),
      );
      final data = (ApiEnvelope.unwrap(response) as Map).cast<String, dynamic>();
      final refreshed = TableSession.fromJson({
        ...session.toJson(),
        'table': data['table'],
        'store': data['store'],
      });
      if (_selectedCode == session.tableCode && _selectionEpoch == epoch &&
          _active?.tableToken == session.tableToken) {
        _active = refreshed;
        await _store.writeSession(refreshed);
      }
      return refreshed;
    } on AppApiException catch (error) {
      business = error;
    } on DioException catch (error) {
      final response = error.response;
      if (response == null) {
        // 无 HTTP 响应：连接层失败（断网 / 超时 / 取消），没有业务结论，
        // 退回缓存的会话继续点餐，不让实时刷新阻断首屏。
        return session;
      }
      // 有响应却抛 DioException（非 2xx 被转成异常的通道）：还原信封里的
      // 业务结论，与下方信封错误统一处理，避免把桌台停用等判定误当网络故障。
      try {
        ApiEnvelope.unwrap(response);
      } on AppApiException catch (envelopeError) {
        business = envelopeError;
      }
      if (business == null) rethrow; // 信封成功却抛错：异常形态原样上抛
    }
    // ---- 业务结论统一处理 ----
    if (business.isSessionExpired && _selectedCode == session.tableCode && _selectionEpoch == epoch) {
      return _create(session.tableCode, previousToken: session.tableToken);
    }
    // 非信封响应（如后端进程未升级返回 404 {"detail":...}、网关错误页）：
    // 刷新拿不到业务结论，会话本身仍有效，退回缓存的会话。
    if (business.code == ApiEnvelope.nonEnvelopeCode) return session;
    throw business;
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
    // 只合并同一选桌代次和同一旧凭据的创建/续期。
    final epoch = _selectionEpoch;
    final key = '$epoch|$tableCode|${previousToken ?? ''}';
    final inFlight = _creating[key];
    if (inFlight != null) return inFlight;
    final task = _createUncached(tableCode, epoch: epoch, previousToken: previousToken);
    _creating[key] = task;
    return task.whenComplete(() => _creating.remove(key));
  }

  Future<TableSession> _createUncached(String tableCode, {required int epoch, String? previousToken}) async {
    final res = await _dio.post<dynamic>('/api/v1/sessions', data: {
      'tableCode': tableCode,
      'deviceInfo': {'ua': 'flutter-web'},
      if (previousToken != null) 'previousToken': previousToken,
    });
    final data = ApiEnvelope.unwrap(res);
    final session = TableSession.fromJson(
      <String, dynamic>{...(data as Map).cast<String, dynamic>(), 'tableCode': tableCode},
    );
    if (_selectedCode == tableCode && _selectionEpoch == epoch) {
      _active = session;
      await _store.writeSession(session);
    }
    return session;
  }
}

final sessionManagerProvider =
    Provider<SessionManager>((ref) => SessionManager(ref.watch(localStoreProvider), ref.watch(appConfigProvider)));

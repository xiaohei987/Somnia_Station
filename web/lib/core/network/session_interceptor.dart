import 'package:dio/dio.dart';

import '../errors.dart';
import 'session_manager.dart';

/// 会话拦截器（ADR-0003 D3）：
/// - 请求携带 `Authorization: Bearer <tableToken>`；
/// - 业务错误 401x → 自动重建会话并**重放原请求恰一次**；重建失败或重放仍失败
///   则向上抛出（由 UI 提示，购物车不受影响——分键存储）。
class AuthInterceptor extends Interceptor {
  AuthInterceptor({required SessionManager sessionManager, required Dio dio})
      : _session = sessionManager,
        _dio = dio;

  final SessionManager _session;
  final Dio _dio;

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    final expectedCode = options.extra['tableCode'];
    if (expectedCode != null && _session.current?.tableCode != expectedCode) {
      return handler.reject(DioException(requestOptions: options,
          error: AppApiException(code: 4011, message: '桌台会话已切换，请重新进入')));
    }
    final token = _session.current?.tableToken;
    if (token != null && !options.extra.containsKey('noAuth')) {
      options.headers['Authorization'] = 'Bearer $token';
    }
    handler.next(options);
  }

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) async {
    final inner = err.error;
    final expired = inner is AppApiException && inner.isSessionExpired;
    final alreadyReplayed = err.requestOptions.extra['replayed'] == true;
    if (!expired || alreadyReplayed) return handler.next(err);
    final expectedCode = err.requestOptions.extra['tableCode'];
    if (expectedCode != null && _session.current?.tableCode != expectedCode) return handler.next(err);

    try {
      await _session.rebuild();
    } on DioException catch (e) {
      return handler.next(e);
    } catch (_) {
      return handler.next(err);
    }

    // 重放原请求恰一次。
    final opts = err.requestOptions..extra['replayed'] = true;
    if (expectedCode != null && _session.current?.tableCode != expectedCode) return handler.next(err);
    final token = _session.current?.tableToken;
    if (token != null) opts.headers['Authorization'] = 'Bearer $token';
    try {
      final res = await _dio.fetch<dynamic>(opts);
      return handler.resolve(res);
    } on DioException catch (e) {
      return handler.next(e);
    }
  }
}

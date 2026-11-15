import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/app_config.dart';
import '../errors.dart';
import 'session_interceptor.dart';
import 'session_manager.dart';
import '../mock/mock_adapter.dart';

/// 响应信封解析：`{code, message, data}`，`code = 0` 成功。
/// 所有网络响应（含会话重建请求）统一经此拆包。
class ApiEnvelope {
  ApiEnvelope._();

  /// 非信封响应的客户端标记码：响应不是 `{code, message, data}` 结构
  /// （如后端未升级返回 FastAPI 默认 `{"detail": ...}`、网关错误页 JSON）。
  /// 区别于服务端业务码 5000，调用方可据此判断「请求没到业务层」。
  static const int nonEnvelopeCode = 5001;

  /// 校验信封并返回 `data`；业务失败抛 [AppApiException]。
  static dynamic unwrap(Response response) {
    final body = response.data;
    if (body is! Map || body['code'] is! num) {
      throw AppApiException(
          code: nonEnvelopeCode, message: '服务响应异常，请稍后重试');
    }
    final code = (body['code'] as num).toInt();
    if (code == 0) return body['data'];
    throw AppApiException(
      code: code,
      message: (body['message'] as String?) ?? '请求失败',
    );
  }
}

/// 信封拦截器：code != 0 时转为携带 [AppApiException] 的 DioException。
class EnvelopeInterceptor extends Interceptor {
  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    final response = err.response;
    if (response != null && response.data is Map) {
      try {
        ApiEnvelope.unwrap(response);
      } on AppApiException catch (businessError) {
        return handler.next(err.copyWith(error: businessError));
      }
    }
    handler.next(err);
  }

  @override
  void onResponse(Response response, ResponseInterceptorHandler handler) {
    try {
      final data = ApiEnvelope.unwrap(response);
      handler.resolve(Response<dynamic>(
        requestOptions: response.requestOptions,
        data: data,
        statusCode: response.statusCode ?? 200,
      ));
    } on AppApiException catch (e) {
      // 第二参数 true：让后续错误拦截器（401x 会话重建重放）继续处理。
      handler.reject(DioException(
        requestOptions: response.requestOptions,
        response: response,
        type: DioExceptionType.badResponse,
        error: e,
      ), true);
    }
  }
}

/// 只读请求静默重试：GET 且网络类异常（非业务错误）时重试一次（F-W012）。
class GetRetryInterceptor extends Interceptor {
  GetRetryInterceptor(this._dio);

  final Dio _dio;

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) async {
    final isNetwork = err.error is! AppApiException;
    final canRetry = err.requestOptions.method.toUpperCase() == 'GET' &&
        isNetwork &&
        err.requestOptions.extra['retried'] != true;
    if (!canRetry) return handler.next(err);

    try {
      final opts = err.requestOptions..extra['retried'] = true;
      final res = await _dio.fetch<dynamic>(opts);
      return handler.resolve(res);
    } on DioException catch (e) {
      return handler.next(e);
    }
  }
}

/// 主 Dio（挂载信封解析 + GET 静默重试 + 401x 会话重建重放）。
final apiClientProvider = Provider<Dio>((ref) {
  final config = ref.watch(appConfigProvider);
  final session = ref.watch(sessionManagerProvider);

  final dio = Dio(BaseOptions(
    baseUrl: config.baseUrl,
    connectTimeout: const Duration(seconds: 10),
    receiveTimeout: const Duration(seconds: 15),
    headers: {'Content-Type': Headers.jsonContentType},
    validateStatus: (code) => code != null && code >= 200 && code < 300,
  ));
  if (config.enableMock) {
    dio.httpClientAdapter = MockAdapter();
  }
  dio.interceptors.addAll([
    EnvelopeInterceptor(),
    GetRetryInterceptor(dio),
    AuthInterceptor(sessionManager: session, dio: dio),
  ]);
  return dio;
});

import 'package:dio/dio.dart';

/// 业务错误：响应信封 `{code, message, data}` 中 `code != 0`（web/docs/spec/api/README.md）。
class AppApiException implements Exception {
  AppApiException({required this.code, required this.message});

  final int code;
  final String message;

  /// 401x：会话失效（ADR-0003 D3：自动重建会话并重放原请求一次）。
  bool get isSessionExpired => code >= 4010 && code <= 4019;

  /// 404x：资源不存在（桌台码无效 / 订单不存在）。
  bool get isNotFound => code >= 4040 && code <= 4049;

  @override
  String toString() => 'AppApiException($code, $message)';
}

/// 统一的用户可读错误文案（F-W012：业务错误优先服务端 message，其余用通用文案，
/// 不暴露技术细节）。
String describeError(Object error) {
  if (error is DioException) {
    final inner = error.error;
    if (inner is AppApiException) return inner.message;
    switch (error.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
      case DioExceptionType.transformTimeout:
      case DioExceptionType.connectionError:
        return '网络开小差了，请检查网络后重试';
      case DioExceptionType.badCertificate:
      case DioExceptionType.cancel:
        return '请求未完成，请重试';
      case DioExceptionType.badResponse:
        return '服务暂时不可用，请稍后重试';
      case DioExceptionType.unknown:
        return '网络开小差了，请重试';
    }
  }
  if (error is AppApiException) return error.message;
  return '出错了，请重试';
}

/// 从 DioException 中提取业务错误码（无则返回 null）。
int? errorCodeOf(Object error) {
  if (error is DioException) {
    final inner = error.error;
    if (inner is AppApiException) return inner.code;
  }
  if (error is AppApiException) return error.code;
  return null;
}

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:somnia_station_web/core/errors.dart';

/// 统一异常文案验收（F-W012）：业务错误优先服务端 message；网络/HTTP/未知
/// 错误用通用文案，不暴露技术细节（状态码原文 / 堆栈）。
AppApiException _api(int code, String message) => AppApiException(code: code, message: message);

void main() {
  test('业务错误：透传服务端 message（如售罄菜品名）', () {
    final e = DioException(
      requestOptions: RequestOptions(path: '/api/v1/orders'),
      error: _api(1001, '菜品「酸梅汤」已售罄'),
    );
    expect(describeError(e), '菜品「酸梅汤」已售罄');
    expect(describeError(_api(1006, '呼叫太频繁，请稍后再试')), '呼叫太频繁，请稍后再试');
  });

  test('网络不可达 / 超时：统一通用文案', () {
    for (final type in [
      DioExceptionType.connectionTimeout,
      DioExceptionType.receiveTimeout,
      DioExceptionType.connectionError,
    ]) {
      final e = DioException(
        requestOptions: RequestOptions(path: '/api/v1/menu'),
        type: type,
      );
      expect(describeError(e), '网络开小差了，请检查网络后重试');
    }
  });

  test('HTTP 层错误（5xx / 网关）：统一文案，不暴露状态码原文', () {
    final e = DioException(
      requestOptions: RequestOptions(path: '/api/v1/menu'),
      type: DioExceptionType.badResponse,
    );
    final text = describeError(e);
    expect(text, '服务暂时不可用，请稍后重试');
    expect(text.contains('Exception'), isFalse);
  });

  test('未知错误：统一文案兜底', () {
    expect(describeError(Exception('boom')), '出错了，请重试');
    expect(describeError('裸字符串'), '出错了，请重试');
  });

  test('错误码提取：401x 会话失效 / 404x 资源不存在（F-W001 路由分支依据）', () {
    final expired = _api(4010, '会话已失效');
    expect(expired.isSessionExpired, isTrue);

    final notFound = _api(4040, '桌台码无效');
    expect(notFound.isNotFound, isTrue);
    expect(errorCodeOf(notFound), 4040);
    expect(errorCodeOf(Exception('无错误码')), isNull);
  });
}

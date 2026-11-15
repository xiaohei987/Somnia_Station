import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:somnia_station_web/core/mock/mock_adapter.dart';
import 'package:somnia_station_web/core/network/api_client.dart';

void main() {
  test('mock 订单列表及详情按会话隔离，幂等重试返回原单', () async {
    final dio = Dio()..httpClientAdapter = MockAdapter();
    dio.interceptors.add(EnvelopeInterceptor());
    Future<String> session() async {
      final result = await dio.post<dynamic>('/api/v1/sessions', data:{'tableCode':'t-01'});
      return (result.data as Map)['tableToken'] as String;
    }
    Options auth(String token) => Options(headers:{'Authorization':'Bearer $token'});
    final first = await session();
    final second = await session();
    expect(first, isNot(second));
    final request = {'clientOrderNo':'mock-idempotent-test', 'items':[
      {'dishId':'d3001', 'skuId':'d3001-bland', 'quantity':1, 'confirmedPrice':500},
    ]};
    final created = await dio.post<dynamic>('/api/v1/orders', data:request, options:auth(first));
    final retried = await dio.post<dynamic>('/api/v1/orders', data:request, options:auth(first));
    final orderId = (created.data as Map)['orderId'];
    expect((retried.data as Map)['orderId'], orderId);
    final own = await dio.get<dynamic>('/api/v1/orders', options:auth(first));
    final other = await dio.get<dynamic>('/api/v1/orders', options:auth(second));
    expect((own.data as Map)['total'], 1);
    expect((other.data as Map)['total'], 0);
    await expectLater(dio.get<dynamic>('/api/v1/orders/$orderId', options:auth(second)), throwsA(isA<DioException>()));
    final renewed = await dio.post<dynamic>('/api/v1/sessions', data:{'tableCode':'t-01', 'previousToken':first});
    expect((renewed.data as Map)['tableToken'], first);
  });
}

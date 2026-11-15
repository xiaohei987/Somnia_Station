import 'dart:convert';
import 'dart:typed_data';
import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:somnia_station_web/core/network/api_client.dart';
import 'package:somnia_station_web/features/order/order_list_controller.dart';
import 'package:somnia_station_web/features/session/session_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';

class FixedSession extends SessionController {
  @override
  Future<TableSession> build(String tableCode) async => TableSession(tableToken:'tt', tableCode:tableCode,
      tableId:'table', tableName:'3号桌', storeName:'门店', storeAnnouncement:'', storeOpen:true);
}

class OrdersAdapter implements HttpClientAdapter {
  RequestOptions? request;
  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<Uint8List>? stream, Future<void>? cancelFuture) async {
    request = options;
    final list = [for (var i=0; i<25; i++) {
      'orderId':'o$i', 'status':'pending_accept', 'diningType':'dine_in',
      'table':{'id':'table','name':'3号桌'}, 'amount':{'total':500},
      'items':[], 'createdAt':'2026-11-07T00:00:00Z',
    }];
    return ResponseBody.fromString(jsonEncode({'code':0,'message':'ok','data':{'list':list,'total':list.length}}),
        200, headers:{Headers.contentTypeHeader:[Headers.jsonContentType]});
  }
  @override
  void close({bool force=false}) {}
}

void main() {
  test('订单页读取服务端同会话完整列表，不受本地 20 条限制', () async {
    final adapter = OrdersAdapter();
    final dio = Dio()..httpClientAdapter = adapter;
    dio.interceptors.add(EnvelopeInterceptor());
    final container = ProviderContainer(overrides:[
      apiClientProvider.overrideWithValue(dio),
      sessionProvider.overrideWith(FixedSession.new),
    ]);
    addTearDown(container.dispose);
    final orders = await container.read(orderListProvider('t1').future);
    expect(orders, hasLength(25));
    expect(adapter.request!.path, '/api/v1/orders');
    expect(adapter.request!.extra['tableCode'], 't1');
  });
}

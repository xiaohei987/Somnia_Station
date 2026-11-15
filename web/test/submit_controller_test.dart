import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/config/app_config.dart';
import 'package:somnia_station_web/core/errors.dart';
import 'package:somnia_station_web/core/network/api_client.dart';
import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/cart/cart_controller.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';
import 'package:somnia_station_web/features/order/order_models.dart';
import 'package:somnia_station_web/features/order/order_repository.dart';
import 'package:somnia_station_web/features/order/submit_controller.dart';
import 'package:somnia_station_web/features/session/session_models.dart';

/// 提交订单验收（F-W008：成功清空购物车跳转 / 失败保留与原因提示 /
/// loading 防重复提交 / F-W012 业务 message 透传）。
const _mockConfig = AppConfig(
  baseUrl: '',
  pollInterval: Duration(seconds: 5),
  enableTakeaway: true,
  enableCallService: true,
);

/// 可编程 stub 适配器：按请求返回预设信封，可挂起以模拟在途请求。
class StubAdapter implements HttpClientAdapter {
  StubAdapter(this.responder);

  final Future<Map<String, dynamic>> Function(RequestOptions options) responder;
  int requests = 0;
  final List<Map<String, dynamic>> bodies = [];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests++;
    final raw = options.data;
    if (raw is Map) bodies.add(raw.cast<String, dynamic>());
    if (raw is String) bodies.add((jsonDecode(raw) as Map).cast<String, dynamic>());
    final body = await responder(options);
    return ResponseBody.fromString(
      jsonEncode(body),
      200,
      headers: {Headers.contentTypeHeader: [Headers.jsonContentType]},
    );
  }

  @override
  void close({bool force = false}) {}
}

Dish _dish(String id) => Dish(
      id: id,
      name: '菜品$id',
      price: 1000,
      image: '',
      description: '',
      monthlySales: 1,
      status: 'on',
      specs: null,
      skus: null,
    );

Sku _sku(String id) =>
    Sku(skuId: id, optionIds: const ['o1', 'o2'], price: 6300);

Map<String, dynamic> _orderEnvelope(String orderId) => {
      'code': 0,
      'message': 'ok',
      'data': {
        'orderId': orderId,
        'status': 'pending_accept',
        'diningType': 'dine_in',
        'table': {'id': 't03', 'name': '3号桌'},
        'amount': {'total': 3000},
        'items': [
          {'dishId': 'd1', 'name': '菜品d1', 'price': 1000, 'quantity': 3},
        ],
        'createdAt': '2026-11-01T12:00:00.000Z',
      },
    };

Future<(ProviderContainer, StubAdapter)> _setup(
    StubAdapter adapter) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final dio = Dio(BaseOptions(
    baseUrl: _mockConfig.baseUrl,
    headers: {'Content-Type': Headers.jsonContentType},
    validateStatus: (code) => code != null && code >= 200 && code < 300,
  ));
  dio.httpClientAdapter = adapter;
  dio.interceptors.add(EnvelopeInterceptor());
  final container = ProviderContainer(overrides: [
    appConfigProvider.overrideWithValue(_mockConfig),
    sharedPrefsProvider.overrideWithValue(prefs),
    apiClientProvider.overrideWithValue(dio),
    orderRepositoryProvider.overrideWithValue(OrderRepository(dio)),
  ]);
  addTearDown(container.dispose);
  return (container, adapter);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('提交成功：创建订单、清空购物车、记录最近订单（F-W008）', () async {
    final adapter = StubAdapter((_) async => _orderEnvelope('o-1001'));
    final (container, _) = await _setup(adapter);

    final cart = container.read(cartProvider('t1').notifier);
    cart.add(_dish('d1'), null);
    cart.add(_dish('d2'), null);
    expect(container.read(cartProvider('t1')).lines.length, 2);

    final order = await container.read(submitProvider('t1').notifier).submit(
          cart: container.read(cartProvider('t1')),
          diners: 3,
          note: '不要香菜',
        );

    expect(order.orderId, 'o-1001');
    expect(order.status, OrderStatus.pendingAccept); // MVP 直接待接单
    // 成功后购物车清空（F-W008）。
    expect(container.read(cartProvider('t1')).isEmpty, isTrue);
    // 最近订单入口已记录（订单页 Tab / F-W009 历史入口）。
    final store = LocalStore((await SharedPreferences.getInstance()));
    expect(store.readLastOrder('t1'), 'o-1001');
    // 提交后回到 idle（按钮恢复可用）。
    expect(container.read(submitProvider('t1')), SubmitPhase.idle);
  });

  test('请求内容：items（dishId+skuId+quantity）/ diners / note（F-W008/F-W014）', () async {
    final adapter = StubAdapter((_) async => _orderEnvelope('o-1002'));
    final (container, _) = await _setup(adapter);

    final cart = container.read(cartProvider('t1').notifier);
    cart.add(_dish('d1'), null);
    cart.increment(container.read(cartProvider('t1')).lines.single.key);
    cart.add(_dish('d2'), _sku('d2-large'));

    await container.read(submitProvider('t1').notifier).submit(
          cart: container.read(cartProvider('t1')),
          diners: 3,
          note: '不要香菜',
        );

    final body = adapter.bodies.single;
    expect(body['diningType'], 'dine_in');
    expect(body['diners'], 3);
    expect(body['note'], '不要香菜');
    final items = (body['items'] as List).cast<Map>();
    expect(items[0]['dishId'], 'd1');
    expect(items[0]['quantity'], 2);
    expect(items[0]['confirmedPrice'], 1000);
    expect(body['clientOrderNo'], isNotEmpty);
    expect(items[0].containsKey('skuId'), isFalse); // 无规格不传 skuId
    expect(items[1]['skuId'], 'd2-large'); // 多规格必传 skuId
  });

  test('打包自取单：diningType=takeaway 且不传 diners（F-W015）', () async {
    final adapter = StubAdapter((_) async => _orderEnvelope('o-1003'));
    final (container, _) = await _setup(adapter);

    final cart = container.read(cartProvider('t1').notifier);
    cart.add(_dish('d1'), null);

    await container.read(submitProvider('t1').notifier).submit(
          cart: container.read(cartProvider('t1')),
          diningType: DiningType.takeaway,
        );

    final body = adapter.bodies.single;
    expect(body['diningType'], 'takeaway');
    expect(body.containsKey('diners'), isFalse); // 打包单不要求人数
  });

  test('提交失败（1001 售罄）：抛业务异常、购物车保留、message 透传（F-W008/F-W012）', () async {
    final adapter = StubAdapter((_) async => {
          'code': 1001,
          'message': '菜品「酸梅汤」已售罄',
          'data': null,
        });
    final (container, _) = await _setup(adapter);

    final cart = container.read(cartProvider('t1').notifier);
    cart.add(_dish('d1'), null);

    Object? caught;
    try {
      await container.read(submitProvider('t1').notifier).submit(
            cart: container.read(cartProvider('t1')),
          );
    } catch (e) {
      caught = e;
    }

    expect(caught, isA<DioException>());
    final apiError = errorCodeOf(caught!);
    expect(apiError, 1001);
    // 服务端 message 优先展示（F-W012）。
    expect(describeError(caught), '菜品「酸梅汤」已售罄');
    // 失败路径购物车保留（F-W008）。
    expect(container.read(cartProvider('t1')).lines.single.dishId, 'd1');
    expect(container.read(submitProvider('t1')), SubmitPhase.idle);
  });

  test('loading 期间重复提交被拒：不产生第二笔请求（F-W008 防重复提交）', () async {
    final gate = Completer<void>();
    final adapter = StubAdapter((options) async {
      await gate.future; // 挂起：模拟在途请求
      return _orderEnvelope('o-1004');
    });
    final (container, _) = await _setup(adapter);

    final cart = container.read(cartProvider('t1').notifier);
    cart.add(_dish('d1'), null);

    final notifier = container.read(submitProvider('t1').notifier);
    final first = notifier.submit(cart: container.read(cartProvider('t1')));
    expect(container.read(submitProvider('t1')), SubmitPhase.submitting);

    // 在途期间再次提交 → 立即抛出，不再发起请求（F-W008 loading 禁点语义）。
    await expectLater(
      notifier.submit(cart: container.read(cartProvider('t1'))),
      throwsStateError,
    );

    gate.complete();
    await first;
    expect(adapter.requests, 1); // 全程仅一笔（防重复提交不产生第二笔订单）
    expect(container.read(submitProvider('t1')), SubmitPhase.idle);
  });

  test('网络结果不明时重试原请求并保留之后修改的购物车', () async {
    var attempt = 0;
    final adapter = StubAdapter((options) async {
      if (attempt++ == 0) {
        throw DioException(requestOptions: options, type: DioExceptionType.connectionError);
      }
      return _orderEnvelope('o-recovered');
    });
    final (container, _) = await _setup(adapter);
    final cart = container.read(cartProvider('t1').notifier);
    cart.add(_dish('d1'), null);
    final submit = container.read(submitProvider('t1').notifier);
    await expectLater(submit.submit(cart: container.read(cartProvider('t1'))), throwsA(isA<DioException>()));
    cart.add(_dish('d2'), null);
    await submit.submit(cart: container.read(cartProvider('t1')));
    expect(adapter.bodies[0]['clientOrderNo'], adapter.bodies[1]['clientOrderNo']);
    expect(adapter.bodies[1]['items'], hasLength(1));
    expect(container.read(cartProvider('t1')).lines.single.dishId, 'd2');
  });

  test('结果不明期间删除后重新加入的同一菜品不会被旧订单清空', () async {
    var attempt = 0;
    final adapter = StubAdapter((options) async {
      if (attempt++ == 0) throw DioException(requestOptions: options, type: DioExceptionType.connectionError);
      return _orderEnvelope('o-recovered');
    });
    final (container, _) = await _setup(adapter);
    final cart = container.read(cartProvider('t1').notifier);
    cart.add(_dish('d1'), null);
    final submit = container.read(submitProvider('t1').notifier);
    await expectLater(submit.submit(cart: container.read(cartProvider('t1'))), throwsA(isA<DioException>()));
    cart.clear();
    cart.add(_dish('d1'), null);
    await submit.submit(cart: container.read(cartProvider('t1')));
    expect(container.read(cartProvider('t1')).lines.single.dishId, 'd1');
  });

  test('页面重建后保留待核查请求与幂等键', () async {
    var attempt = 0;
    final adapter = StubAdapter((options) async {
      if (attempt++ == 0) throw DioException(requestOptions: options, type: DioExceptionType.connectionError);
      return _orderEnvelope('o-recovered');
    });
    final (first, _) = await _setup(adapter);
    first.read(cartProvider('t1').notifier).add(_dish('d1'), null);
    await expectLater(first.read(submitProvider('t1').notifier).submit(cart:first.read(cartProvider('t1'))), throwsA(isA<DioException>()));
    final second = ProviderContainer(overrides: [
      appConfigProvider.overrideWithValue(_mockConfig),
      sharedPrefsProvider.overrideWithValue(first.read(sharedPrefsProvider)),
      apiClientProvider.overrideWithValue(first.read(apiClientProvider)),
      orderRepositoryProvider.overrideWithValue(first.read(orderRepositoryProvider)),
    ]);
    addTearDown(second.dispose);
    final recovered = second.read(submitProvider('t1').notifier);
    expect(recovered.pendingCart!.totalFen, 1000);
    await recovered.submit(cart:second.read(cartProvider('t1')));
    expect(adapter.bodies[0]['clientOrderNo'], adapter.bodies[1]['clientOrderNo']);
    expect(second.read(cartProvider('t1')).isEmpty, isTrue);
  });

  test('待核查订单属于旧会话时先要求人工核对', () async {
    final adapter = StubAdapter((options) async => throw DioException(requestOptions:options, type:DioExceptionType.connectionError));
    final (first, _) = await _setup(adapter);
    final store = first.read(localStoreProvider);
    TableSession session(String token, String code) => TableSession(tableToken:token, tableCode:code, tableId:'t03', tableName:'3号桌', storeName:'门店', storeAnnouncement:'', storeOpen:true);
    await store.writeSession(session('old-token', 't1'));
    first.read(cartProvider('t1').notifier).add(_dish('d1'), null);
    await expectLater(first.read(submitProvider('t1').notifier).submit(cart:first.read(cartProvider('t1'))), throwsA(isA<DioException>()));
    await store.writeSession(session('new-token', 'new-code'));
    final second = ProviderContainer(overrides: [
      appConfigProvider.overrideWithValue(_mockConfig),
      sharedPrefsProvider.overrideWithValue(first.read(sharedPrefsProvider)),
      apiClientProvider.overrideWithValue(first.read(apiClientProvider)),
      orderRepositoryProvider.overrideWithValue(first.read(orderRepositoryProvider)),
    ]);
    addTearDown(second.dispose);
    final recovered = second.read(submitProvider('new-code').notifier);
    expect(recovered.pendingSessionMismatch, isTrue);
    await expectLater(recovered.submit(cart:second.read(cartProvider('new-code'))), throwsStateError);
    expect(adapter.requests, 1);
    await recovered.clearReconciledAttempt();
    expect(store.readPendingOrder('t1'), isNull);
  });
}

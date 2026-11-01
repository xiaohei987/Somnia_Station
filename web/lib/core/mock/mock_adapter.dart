import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';

/// 内置 mock 适配器（`API_BASE_URL` 为空时启用）。
///
/// 严格按 web/docs/spec/api/ 各文档的数据结构返回，并模拟状态推进，
/// 覆盖全部验收场景（F-W001 错误码 / F-W003 售罄 / F-W008 下单校验 /
/// F-W009 轮询推进与拒单 / F-W013 冷却 / F-W014 不可售组合 / F-W015 取餐号 /
/// ADR-0003 401x 重建重放）。
///
/// **单例**：主 Dio 与会话管理器的 Dio 共享同一份模拟状态
/// （token 注册表 / 订单 / 冷却计时），否则 401x 重建重放无法闭环。
class MockAdapter implements HttpClientAdapter {
  factory MockAdapter() => _instance;

  MockAdapter._();

  static final MockAdapter _instance = MockAdapter._();
  final Map<String, Map<String, dynamic>> _tables = {
    't-a1b2c3': _store(open: true),
    't-closed': _store(open: false),
    't-expired': _store(open: true),
  };

  int _sessionSeq = 0;
  final Map<String, String> _tokenToTable = {};
  int _orderSeq = 0;
  int _pickupSeq = 17;
  int _callSeq = 0;
  final Map<String, int> _lastCallAt = {};
  final Map<String, _MockOrder> _orders = {};

  static Map<String, dynamic> _store({required bool open}) => {
        'name': 'XX 饭店',
        'announcement': '今日推荐：水煮鱼；本店支持线下收款',
        'open': open,
      };

  // ---------- HttpClientAdapter ----------

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    await Future<void>.delayed(const Duration(milliseconds: 250));
    final path = options.uri.path;
    final method = options.method.toUpperCase();

    try {
      final data = await _route(method, path, options);
      return _body(_envelope(0, 'ok', data));
    } on _MockError catch (e) {
      return _body(_envelope(e.code, e.message, null));
    } catch (e) {
      return _body(_envelope(5000, 'mock 内部错误: $e', null));
    }
  }

  @override
  void close({bool force = false}) {}

  Future<Map<String, dynamic>> _route(
    String method,
    String path,
    RequestOptions options,
  ) async {
    if (method == 'POST' && path == '/api/v1/sessions') return _session(options);
    if (method == 'GET' && path.startsWith('/api/v1/tables/')) {
      _requireToken(options);
      return _table(path.split('/').last);
    }
    if (method == 'GET' && path == '/api/v1/menu') {
      _requireToken(options);
      return {'categories': _menu()};
    }
    if (method == 'POST' && path == '/api/v1/orders') return _createOrder(options);
    if (method == 'GET' && path.startsWith('/api/v1/orders/')) {
      return _getOrder(_requireToken(options), path.split('/').last);
    }
    if (method == 'POST' && path == '/api/v1/service-calls') return _callService(options);
    throw _MockError(4040, 'mock 未实现的接口: $method $path');
  }

  Map<String, dynamic> _envelope(int code, String message, dynamic data) => {
        'code': code,
        'message': message,
        'data': data,
      };

  ResponseBody _body(Map<String, dynamic> envelope) => ResponseBody.fromString(
        jsonEncode(envelope),
        200,
        headers: {
          Headers.contentTypeHeader: [Headers.jsonContentType],
        },
      );

  // ---------- 会话（F-W001 / ADR-0003） ----------

  Map<String, dynamic> _session(RequestOptions options) {
    final body = _decode(options);
    final code = body['tableCode'] as String? ?? '';
    final store = _tables[code];
    if (code == 't-stopped') throw _MockError(1003, '桌台已停用');
    if (store == null) throw _MockError(4040, '桌台码无效');

    _sessionSeq++;
    final table = _tableRow(code);
    // t-expired：首次会话签发“毒 token”（不注册），模拟会话提前失效 →
    // 客户端 401x 重建会话后重放成功（ADR-0003 D3 演示）。
    final token = (code == 't-expired' && _sessionSeq == 1)
        ? 'tt_expired_poison'
        : 'tt_${code.replaceAll('-', '_')}_$_sessionSeq';
    _tokenToTable[token] = code;

    return {
      'tableToken': token,
      'table': table,
      'store': store,
    };
  }

  Map<String, dynamic> _table(String code) {
    final store = _tables[code];
    if (code == 't-stopped') throw _MockError(1003, '桌台已停用');
    if (store == null) throw _MockError(4040, '桌台码无效');
    return {'table': _tableRow(code), 'store': store};
  }

  Map<String, dynamic> _tableRow(String code) => {
        'id': code.replaceAll('t-', 't0'),
        'name': code == 't-closed' ? '2号桌' : '3号桌',
      };

  // ---------- 下单（F-W008 / F-W014 / F-W015） ----------

  Map<String, dynamic> _createOrder(RequestOptions options) {
    final tableCode = _tableCodeOf(_requireToken(options));
    final body = _decode(options);
    if (tableCode == 't-closed') throw _MockError(1002, '门店未营业');

    final dishes = _dishIndex();
    final diningType = (body['diningType'] as String?) ?? 'dine_in';
    final items = <Map<String, dynamic>>[];
    var total = 0;

    for (final raw in (body['items'] as List).cast<Map>()) {
      final dishId = raw['dishId'] as String;
      final quantity = (raw['quantity'] as num).toInt();
      final dish = dishes[dishId];
      if (dish == null) throw _MockError(1005, '所选规格已失效或被调整，请重新选择');
      if (dish['status'] == 'soldout') {
        throw _MockError(1001, '菜品「${dish['name']}」已售罄');
      }
      final specs = dish['specs'] as List?;
      final skus = dish['skus'] as List?;
      var unit = dish['price'] as int;
      List<String>? specNames;
      String? skuId;
      if (specs != null && specs.isNotEmpty) {
        skuId = raw['skuId'] as String?;
        final sku = skus!.cast<Map<String, dynamic>>().where((s) => s['skuId'] == skuId).toList();
        if (skuId == null || sku.isEmpty) {
          throw _MockError(1005, '所选规格已失效或被调整，请重新选择');
        }
        unit = sku.first['price'] as int;
        specNames = _specNamesOf(dish, (sku.first['optionIds'] as List).cast<String>());
      }
      total += unit * quantity;
      items.add({
        'dishId': dishId,
        if (skuId != null) 'skuId': skuId,
        'name': dish['name'] as String,
        if (specNames != null) 'specs': specNames,
        'price': unit,
        'quantity': quantity,
      });
    }

    _orderSeq++;
    final now = DateTime.now();
    final note = (body['note'] as String?) ?? '';
    final orderId = 'o20261101${_orderSeq.toString().padLeft(3, '0')}';
    final reject = note.contains('测试拒单');
    _orders[orderId] = _MockOrder(
      orderId: orderId,
      diningType: diningType,
      tableCode: tableCode,
      total: total,
      items: items,
      createdAt: now,
      reject: reject,
      pickupNo: diningType == 'takeaway' ? 'P-${_pickupSeq++}' : null,
    );

    return {
      'orderId': orderId,
      'status': 'pending_accept',
      'diningType': diningType,
      if (diningType != 'takeaway') 'table': _tableRow(tableCode),
      if (diningType == 'takeaway') 'pickupNo': _orders[orderId]!.pickupNo,
      'amount': {'total': total},
      'items': items,
      'createdAt': now.toUtc().toIso8601String(),
    };
  }

  Map<String, dynamic> _getOrder(String token, String orderId) {
    _tableCodeOf(token);
    final order = _orders[orderId];
    if (order == null) throw _MockError(4040, '订单不存在');
    final elapsed = DateTime.now().difference(order.createdAt);
    var status = 'pending_accept';
    String? rejectReason;
    if (order.reject && elapsed > const Duration(seconds: 6)) {
      status = 'cancelled';
      rejectReason = '菜品临时缺货，已为您拒单，欢迎重新下单';
    } else if (elapsed > const Duration(seconds: 20)) {
      status = 'completed';
    } else if (elapsed > const Duration(seconds: 8)) {
      status = 'cooking';
    }

    return {
      'orderId': order.orderId,
      'status': status,
      if (rejectReason != null) 'rejectReason': rejectReason,
      'diningType': order.diningType,
      if (order.diningType != 'takeaway') 'table': _tableRow(order.tableCode),
      if (order.pickupNo != null) 'pickupNo': order.pickupNo,
      'amount': {'total': order.total},
      'items': order.items,
      'createdAt': order.createdAt.toUtc().toIso8601String(),
      'updatedAt': DateTime.now().toUtc().toIso8601String(),
    };
  }

  // ---------- 呼叫服务（F-W013） ----------

  Map<String, dynamic> _callService(RequestOptions options) {
    final tableCode = _tableCodeOf(_requireToken(options));
    final now = DateTime.now().millisecondsSinceEpoch;
    final last = _lastCallAt[tableCode];
    if (last != null && now - last < 60 * 1000) {
      throw _MockError(1006, '呼叫太频繁，请稍后再试');
    }
    _lastCallAt[tableCode] = now;
    _callSeq++;
    return {
      'callId': 'sc20261101${_callSeq.toString().padLeft(3, '0')}',
      'table': _tableRow(tableCode),
      'cooldownSeconds': 60,
      'createdAt': DateTime.now().toUtc().toIso8601String(),
    };
  }

  // ---------- 工具 ----------

  String _requireToken(RequestOptions options) {
    final auth = options.headers['Authorization'] as String?;
    if (auth == null || !auth.startsWith('Bearer ')) {
      throw _MockError(4010, '会话已失效');
    }
    final token = auth.substring(7);
    if (!_tokenToTable.containsKey(token)) throw _MockError(4010, '会话已失效');
    return token;
  }

  String _tableCodeOf(String token) => _tokenToTable[token] ?? '';

  Map<String, dynamic> _decode(RequestOptions options) {
    final data = options.data;
    if (data == null) return {};
    if (data is Map) return data.cast<String, dynamic>();
    if (data is String) return (jsonDecode(data) as Map).cast<String, dynamic>();
    return {};
  }

  List<String> _specNamesOf(Map<String, dynamic> dish, List<String> optionIds) {
    final names = <String>[];
    for (final group in (dish['specs'] as List).cast<Map<String, dynamic>>()) {
      for (final opt in (group['options'] as List).cast<Map<String, dynamic>>()) {
        if (optionIds.contains(opt['id'])) names.add(opt['name'] as String);
      }
    }
    return names;
  }

  /// 菜单种子数据（menu.md 结构）。含：多规格（不可售组合缺省）、售罄、
  /// 无图 / 无描述菜品，覆盖 F-W002/003/005/006/014 的验收分支。
  List<Map<String, dynamic>> _menu() => [
        {
          'id': 'c01', 'name': '热菜', 'sort': 1,
          'dishes': [
            {
              'id': 'd1001', 'name': '水煮鱼', 'price': 5800,
              'image': '', 'description': '鲜活草鱼，麻辣鲜香', 'monthlySales': 321,
              'status': 'on',
              'specs': [
                {
                  'groupId': 'sg01', 'name': '辣度', 'required': true,
                  'options': [
                    {'id': 'op01', 'name': '不辣', 'priceDelta': 0},
                    {'id': 'op02', 'name': '中辣', 'priceDelta': 0},
                  ],
                },
                {
                  'groupId': 'sg02', 'name': '份量', 'required': true,
                  'options': [
                    {'id': 'op03', 'name': '小份', 'priceDelta': 0},
                    {'id': 'op04', 'name': '大份', 'priceDelta': 500},
                  ],
                },
              ],
              'skus': [
                {'skuId': 'd1001-bland-small', 'optionIds': ['op01', 'op03'], 'price': 5800},
                {'skuId': 'd1001-mid-small', 'optionIds': ['op02', 'op03'], 'price': 5800},
                {'skuId': 'd1001-mid-large', 'optionIds': ['op02', 'op04'], 'price': 6300},
              ],
            },
            {
              'id': 'd1002', 'name': '宫保鸡丁', 'price': 3800,
              'image': '', 'description': '', 'monthlySales': 210, 'status': 'on',
            },
            {
              'id': 'd1010', 'name': '麻婆豆腐', 'price': 2800,
              'image': '', 'description': '经典川味', 'monthlySales': 158, 'status': 'on',
            },
          ],
        },
        {
          'id': 'c02', 'name': '凉菜', 'sort': 2,
          'dishes': [
            {
              'id': 'd1004', 'name': '拍黄瓜', 'price': 1200,
              'image': '', 'description': '', 'monthlySales': 96, 'status': 'on',
            },
            {
              'id': 'd1005', 'name': '口水鸡', 'price': 2600,
              'image': '', 'description': '红油香辣', 'monthlySales': 87, 'status': 'on',
            },
          ],
        },
        {
          'id': 'c03', 'name': '主食', 'sort': 3,
          'dishes': [
            {
              'id': 'd1006', 'name': '米饭', 'price': 200,
              'image': '', 'description': '', 'monthlySales': 520, 'status': 'on',
            },
            {
              'id': 'd1007', 'name': '担担面', 'price': 1800,
              'image': '', 'description': '', 'monthlySales': 143, 'status': 'on',
            },
          ],
        },
        {
          'id': 'c04', 'name': '酒水饮品', 'sort': 4,
          'dishes': [
            {
              'id': 'd1008', 'name': '酸梅汤', 'price': 800,
              'image': '', 'description': '现熬酸梅汤', 'monthlySales': 402,
              'status': 'soldout',
            },
            {
              'id': 'd1009', 'name': '鲜榨橙汁', 'price': 1500,
              'image': '', 'description': '', 'monthlySales': 65, 'status': 'on',
            },
          ],
        },
      ];

  Map<String, Map<String, dynamic>> _dishIndex() {
    final index = <String, Map<String, dynamic>>{};
    for (final category in _menu()) {
      for (final dish in (category['dishes'] as List).cast<Map<String, dynamic>>()) {
        index[dish['id'] as String] = dish;
      }
    }
    return index;
  }
}

class _MockError implements Exception {
  _MockError(this.code, this.message);

  final int code;
  final String message;
}

class _MockOrder {
  _MockOrder({
    required this.orderId,
    required this.diningType,
    required this.tableCode,
    required this.total,
    required this.items,
    required this.createdAt,
    required this.reject,
    required this.pickupNo,
  });

  final String orderId;
  final String diningType;
  final String tableCode;
  final int total;
  final List<Map<String, dynamic>> items;
  final DateTime createdAt;
  final bool reject;
  final String? pickupNo;
}

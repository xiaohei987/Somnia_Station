import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';

/// 内置 mock 适配器（`API_BASE_URL` 为空时启用）。
///
/// 严格按 docs/spec/api/ 各文档（web-* 前缀草案）的数据结构返回，并模拟状态推进，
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

  // ---------- 桌台注册表（选桌需求，2026-11-02） ----------
  // 可选桌台 t-01 ~ t-08；演示专用码：t-a1b2c3（正常）/ t-closed（未营业）/
  // t-expired（会话失效演示）/ t-stopped（停用，不在注册表，session 时特判）。
  static const Map<String, String> _tableNames = {
    't-01': '1号桌', 't-02': '2号桌', 't-03': '3号桌', 't-04': '4号桌',
    't-05': '5号桌', 't-06': '6号桌', 't-07': '7号桌', 't-08': '8号桌',
    't-a1b2c3': '3号桌', 't-closed': '9号桌', 't-expired': '4号桌',
  };
  static const List<String> _selectableTables = [
    't-01', 't-02', 't-03', 't-04', 't-05', 't-06', 't-07', 't-08',
  ];
  // 初始即有人用餐的桌台（演示静态占用；动态占用由订单推导）。
  static const Set<String> _baseOccupied = {'t-02', 't-05', 't-07'};

  int _sessionSeq = 0;
  final Map<String, String> _tokenToTable = {};
  int _orderSeq = 0;
  int _pickupSeq = 17;
  int _callSeq = 0;
  final Map<String, int> _lastCallAt = {};
  final Map<String, int> _lastCheckoutAt = {};
  final Map<String, _MockOrder> _orders = {};
  final Map<String, String> _idempotentOrders = {};

  Map<String, dynamic> _storeOf(String code) => {
        'name': 'XX 烧烤',
        'announcement': '今日推荐：香菜牛肉 / 掌中宝 / 烤韭菜；本店支持线下收款',
        'open': code != 't-closed',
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
    if (method == 'GET' && path == '/api/v1/tables') {
      _requireToken(options);
      return {'tables': _tableList()};
    }
    if (method == 'GET' && path == '/api/v1/session-context') {
      return _table(_tableCodeOf(_requireToken(options)));
    }
    if (method == 'GET' && path.startsWith('/api/v1/tables/')) {
      return _table(path.split('/').last);
    }
    if (method == 'GET' && path == '/api/v1/menu') {
      _requireToken(options);
      return {'categories': _menu()};
    }
    if (method == 'POST' && path == '/api/v1/orders') return _createOrder(options);
    if (method == 'GET' && path == '/api/v1/orders') {
      final token = _requireToken(options);
      final ids = _orders.values.where((order) => order.ownerToken == token).map((order) => order.orderId).toList().reversed;
      final list = [for (final id in ids) _getOrder(token, id)];
      return {'list': list, 'total': list.length};
    }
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
    if (code == 't-stopped') throw _MockError(1003, '桌台已停用');
    if (!_tableNames.containsKey(code)) throw _MockError(4040, '桌台码无效');

    final previous = body['previousToken'] as String?;
    if (previous != null) {
      if (_tokenToTable[previous] != code) throw _MockError(4011, '桌台会话已失效，请重新扫码');
      return {'tableToken': previous, 'table': _tableRow(code), 'store': _storeOf(code)};
    }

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
      'store': _storeOf(code),
    };
  }

  Map<String, dynamic> _table(String code) {
    if (code == 't-stopped') throw _MockError(1003, '桌台已停用');
    if (!_tableNames.containsKey(code)) throw _MockError(4040, '桌台码无效');
    return {'table': _tableRow(code), 'store': _storeOf(code)};
  }

  Map<String, dynamic> _tableRow(String code) => {
        'id': code.replaceAll('-', ''),
        'name': _tableNames[code] ?? code,
      };

  // ---------- 下单（F-W008 / F-W014 / F-W015） ----------

  Map<String, dynamic> _createOrder(RequestOptions options) {
    final token = _requireToken(options);
    final tableCode = _tableCodeOf(token);
    final body = _decode(options);
    final clientOrderNo = (body['clientOrderNo'] as String?) ?? '';
    final idempotencyKey = '$token|$clientOrderNo';
    final previousOrder = clientOrderNo.isEmpty ? null : _idempotentOrders[idempotencyKey];
    if (previousOrder != null) return _getOrder(token, previousOrder);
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
      if (raw['confirmedPrice'] != unit) {
        throw _MockError(1008, '菜品价格已变化，请重新确认');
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
      ownerToken: token,
      total: total,
      items: items,
      createdAt: now,
      reject: reject,
      pickupNo: diningType == 'takeaway' ? 'P-${_pickupSeq++}' : null,
    );
    if (clientOrderNo.isNotEmpty) _idempotentOrders[idempotencyKey] = orderId;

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
    if (order == null || order.ownerToken != token) throw _MockError(4040, '订单不存在');
    final status = _statusOf(order);
    final rejectReason = status == 'cancelled'
        ? '菜品临时缺货，已为您拒单，欢迎重新下单'
        : null;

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

  /// 订单状态推进（时间驱动）：拒单备注 6s → cancelled；20s → completed；
  /// 8s → cooking；否则 pending_accept。
  String _statusOf(_MockOrder order) {
    final elapsed = DateTime.now().difference(order.createdAt);
    if (order.reject && elapsed > const Duration(seconds: 6)) return 'cancelled';
    if (elapsed > const Duration(seconds: 20)) return 'completed';
    if (elapsed > const Duration(seconds: 8)) return 'cooking';
    return 'pending_accept';
  }

  bool _isTerminal(String status) => status == 'completed' || status == 'cancelled';

  // ---------- 桌台列表（选桌，2026-11-02 需求） ----------

  /// 有人 = 静态演示占用 ∨ 该桌存在进行中的堂食单（非终态）。
  bool _isOccupied(String code) =>
      _baseOccupied.contains(code) ||
      _orders.values.any((o) =>
          o.tableCode == code &&
          o.diningType != 'takeaway' &&
          !_isTerminal(_statusOf(o)));

  List<Map<String, dynamic>> _tableList() => [
        for (final code in _selectableTables)
          {
            'code': code,
            'id': code.replaceAll('-', ''),
            'name': _tableNames[code],
            'status': _isOccupied(code) ? 'dining' : 'idle',
          },
      ];

  // ---------- 呼叫服务（F-W013；kind=bill 为结账呼叫，2026-11-04 对齐后端契约） ----------

  Map<String, dynamic> _callService(RequestOptions options) {
    final tableCode = _tableCodeOf(_requireToken(options));
    final body = _decode(options);
    // kind：service 普通呼叫 / bill 结账呼叫（与后端 ServiceCallCreate 一致）。
    final kind = (body['kind'] as String?) ?? 'service';
    final isBill = kind == 'bill';
    final now = DateTime.now().millisecondsSinceEpoch;
    // 结账与普通呼叫分别冷却，互不挤占（呼叫服务员 ≠ 呼叫结账）。
    final last = isBill ? _lastCheckoutAt[tableCode] : _lastCallAt[tableCode];
    if (last != null && now - last < 60 * 1000) {
      // 1007 = 后端 E_COOLDOWN（操作过于频繁）。
      throw _MockError(
          1007, isBill ? '结账通知已发送，请稍候' : '呼叫太频繁，请稍后再试');
    }
    if (isBill) {
      _lastCheckoutAt[tableCode] = now;
    } else {
      _lastCallAt[tableCode] = now;
    }
    _callSeq++;
    // 响应结构对齐后端 service_call_dto（+ cooldownSeconds）。
    return {
      'id': 'sc20261101${_callSeq.toString().padLeft(3, '0')}',
      'kind': kind,
      'status': 'pending',
      'table': _tableRow(tableCode),
      'note': '',
      'cooldownSeconds': 60,
      'createdAt': DateTime.now().toUtc().toIso8601String(),
      'resolvedAt': null,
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

  /// 菜单种子数据（menu.md 结构）：烧烤菜单 52 品（2026-11 用户提供价目表），
  /// 按牛羊猪肉串 / 鸡鸭串 / 海鲜鱼串 / 蔬菜菌菇 / 主食小吃 5 分类组织；
  /// 全部在售菜品带辣度规格（F-W014），干鱿鱼售罄演示（F-W003）。
  /// 图片来自公开美食站（下厨房 / 美食天下 / 摄图网等），仅供本地 mock 演示。
  List<Map<String, dynamic>> _menu() => [
        {
          'id': 'c01', 'name': '牛羊猪肉串', 'sort': 1,
          'dishes': [
            _dish('d3001', '香菜牛肉', 500, MockMenuImg.beef1, description: '牛肉卷香菜，招牌', sales: 512),
            _dish('d3002', '紫苏牛肉', 500, MockMenuImg.beef3, description: '紫苏叶卷牛肉', sales: 187),
            _dish('d3003', '泡椒牛肉', 500, MockMenuImg.beef4, description: '泡椒夹心', sales: 165),
            _dish('d3004', '肥牛', 400, MockMenuImg.beef5, sales: 243),
            _dish('d3005', '瘦牛', 300, MockMenuImg.beef6, sales: 198),
            _dish('d3006', '牛肋条', 500, MockMenuImg.beef7, description: '带筋肋条', sales: 156),
            _dish('d3007', '牛百叶', 500, MockMenuImg.beef9, sales: 88),
            _dish('d3008', '胸口油', 500, MockMenuImg.pork4, description: '脆弹耐嚼', sales: 97),
            _dish('d3009', '猪鞭', 400, MockMenuImg.pork1, sales: 76),
            _dish('d3010', '猪眼', 1000, MockMenuImg.beef8, description: '重口味首选', sales: 54),
            _dish('d3011', '隔山肉', 400, MockMenuImg.pork2, sales: 61),
            _dish('d3012', '五花', 400, MockMenuImg.pork3, description: '肥瘦相间', sales: 389, spicy: true),
            _dish('d3013', '小肠', 400, MockMenuImg.pork5, sales: 132),
            _dish('d3014', '猪雪花', 500, MockMenuImg.pork6, description: '雪花纹理', sales: 84),
            _dish('d3015', '脆肚', 400, MockMenuImg.beef10, sales: 59),
            _dish('d3016', '排骨肉', 600, MockMenuImg.beef2, sales: 143),
            _dish('d3017', '羊肉', 300, MockMenuImg.lambA, description: '炭火现烤', sales: 335),
          ],
        },
        {
          'id': 'c02', 'name': '鸡鸭串', 'sort': 2,
          'dishes': [
            _dish('d3018', '鸡爪', 400, MockMenuImg.chickenFeet1, sales: 176),
            _dish('d3019', '鸡尖', 300, MockMenuImg.chickenFeet2, sales: 154),
            _dish('d3020', '鸡脚筋', 400, MockMenuImg.cartilage1, description: '脆骨', sales: 118),
            _dish('d3021', '大翅', 900, MockMenuImg.chickenFeet3, description: '整只', sales: 201),
            _dish('d3022', '中翅', 1000, MockMenuImg.cartilage3, description: '整只', sales: 233),
            _dish('d3023', '掌中宝', 400, MockMenuImg.cartilage2, sales: 287),
            _dish('d3024', '鸭肾', 400, MockMenuImg.lambB, description: '弹牙', sales: 92),
          ],
        },
        {
          'id': 'c03', 'name': '海鲜鱼串', 'sort': 3,
          'dishes': [
            _dish('d3025', '鱼腩', 400, MockMenuImg.fish1, sales: 85),
            _dish('d3026', '鱼尾', 600, MockMenuImg.fish2, sales: 71),
            _dish('d3027', '鱿鱼片', 400, MockMenuImg.squid1, sales: 169),
            _dish('d3028', '鱿鱼须', 500, MockMenuImg.squid2, sales: 192),
            _dish('d3029', '虾', 500, MockMenuImg.squid4, sales: 224),
            _dish('d3030', '鸡皮虾', 500, MockMenuImg.octopus2, sales: 103),
            _dish('d3031', '秋刀鱼', 1000, MockMenuImg.fish3, description: '整条烤制', sales: 128),
            _dish('d3032', '干鱿鱼', 1500, MockMenuImg.squid3, description: '整条烤制', sales: 96, status: 'soldout'),
            _dish('d3033', '章鱼饼', 500, MockMenuImg.octopus1, sales: 87),
            _dish('d3034', '鱼翅', 500, MockMenuImg.fish4, sales: 66),
            _dish('d3035', '多味鱼', 400, MockMenuImg.fish1, sales: 74),
          ],
        },
        {
          'id': 'c04', 'name': '蔬菜菌菇', 'sort': 4,
          'dishes': [
            _dish('d3036', '玉米', 400, MockMenuImg.corn1, description: '一扎', sales: 341, spicy: true),
            _dish('d3037', '豆皮', 200, MockMenuImg.corn2, sales: 276),
            _dish('d3038', '韭菜', 200, MockMenuImg.chive1, description: '经典素串', sales: 465, spicy: true),
            _dish('d3039', '韭黄', 300, MockMenuImg.chive2, sales: 112),
            _dish('d3040', '韭花', 300, MockMenuImg.chive3, sales: 98),
            _dish('d3041', '娃娃菜', 200, MockMenuImg.corn3, sales: 187),
            _dish('d3042', '西葫芦', 200, MockMenuImg.chive4, sales: 89),
            _dish('d3043', '辣椒', 300, MockMenuImg.chive2, sales: 76),
            _dish('d3044', '香菇', 300, MockMenuImg.corn2, sales: 134),
            _dish('d3045', '金针菇', 200, MockMenuImg.chive4, sales: 258),
            _dish('d3046', '油麦菜', 200, MockMenuImg.corn3, sales: 67),
            _dish('d3047', '茄子', 1000, MockMenuImg.eggplant1, description: '整只烤制，蒜蓉', sales: 312, spicy: true),
            _dish('d3048', '芋头', 300, MockMenuImg.corn1, sales: 58),
          ],
        },
        {
          'id': 'c05', 'name': '主食小吃', 'sort': 5,
          'dishes': [
            _dish('d3049', '年糕', 200, MockMenuImg.octopus3, description: '软糯焦香', sales: 219),
            _dish('d3050', '面筋', 200, MockMenuImg.lambD, sales: 296),
            _dish('d3051', '火腿肠', 300, MockMenuImg.lambE, description: '整根烤制', sales: 175),
            _dish('d3052', '热狗', 200, MockMenuImg.lambC, sales: 143),
          ],
        },
      ];

  /// 菜品构造（menu.md 字段口径：price 为整数分）。
  /// 默认带辣度规格（烧烤串串通用：不辣 / 微辣 / 中辣，零差价）；
  /// 加购前必须完成必选规格（F-W014）。
  Map<String, dynamic> _dish(
    String id,
    String name,
    int price,
    String image, {
    String description = '',
    int sales = 100,
    String status = 'on',
    bool spicy = true,
  }) =>
      {
        'id': id,
        'name': name,
        'price': price,
        'image': image,
        'description': description,
        'monthlySales': sales,
        'status': status,
        if (spicy) 'specs': _spicySpecs(),
        if (spicy) 'skus': _spicySkus(id, price),
      };

  /// 辣度规格组（F-W014 演示：必选、零差价）。
  List<Map<String, dynamic>> _spicySpecs() => [
        {
          'groupId': 'sg-spicy',
          'name': '辣度',
          'required': true,
          'options': [
            {'id': 'op-bland', 'name': '不辣', 'priceDelta': 0},
            {'id': 'op-mid', 'name': '微辣', 'priceDelta': 0},
            {'id': 'op-hot', 'name': '中辣', 'priceDelta': 0},
          ],
        },
      ];

  List<Map<String, dynamic>> _spicySkus(String dishId, int price) => [
        {'skuId': '$dishId-bland', 'optionIds': ['op-bland'], 'price': price},
        {'skuId': '$dishId-mid', 'optionIds': ['op-mid'], 'price': price},
        {'skuId': '$dishId-hot', 'optionIds': ['op-hot'], 'price': price},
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
    required this.ownerToken,
    required this.total,
    required this.items,
    required this.createdAt,
    required this.reject,
    required this.pickupNo,
  });

  final String orderId;
  final String diningType;
  final String tableCode;
  final String ownerToken;
  final int total;
  final List<Map<String, dynamic>> items;
  final DateTime createdAt;
  final bool reject;
  final String? pickupNo;
}

/// 菜品图片池（mock 演示用）。
///
/// 全部为工程内本地图（web/images/menu/，随 Flutter 构建同源提供）：
/// 原 chuimg / 699pic 图床有 Referer 防盗链，nximg / zhimg / sinaimg 直链在
/// CanvasKit 下因 CORS 加载失败，2026-11-07 起全部下载内化，不再使用外链；
/// 任何图片加载失败时 UI 自动回退占位图（见 DishCard）。
class MockMenuImg {
  MockMenuImg._();

  // 牛肉串（下厨房 / 美食天下）
  static const beef1 = '/images/menu/beef1.jpg';
  static const beef2 = '/images/menu/beef2.jpg';
  static const beef3 = '/images/menu/beef3.jpg';
  static const beef4 = '/images/menu/beef4.jpg';
  static const beef5 = '/images/menu/beef5.jpg';
  static const beef6 = '/images/menu/beef6.jpg';
  static const beef7 = '/images/menu/beef7.jpg';
  static const beef8 = '/images/menu/beef8.jpg';
  static const beef9 = '/images/menu/beef9.jpg';
  static const beef10 = '/images/menu/beef10.jpg';

  // 羊肉串
  static const lambA = '/images/menu/lambA.jpg';
  static const lambB = '/images/menu/lambB.jpg';
  static const lambC = '/images/menu/lambC.jpg';
  static const lambD = '/images/menu/lambD.jpg';
  static const lambE = '/images/menu/lambE.jpg';

  // 五花肉串
  static const pork1 = '/images/menu/pork1.jpg';
  static const pork2 = '/images/menu/pork2.jpg';
  static const pork3 = '/images/menu/pork3.jpg';
  static const pork4 = '/images/menu/pork4.jpg';
  static const pork5 = '/images/menu/pork5.jpg';
  static const pork6 = '/images/menu/pork6.jpg';

  // 鸡爪 / 鸡翅
  static const chickenFeet1 = '/images/menu/chickenFeet1.jpg';
  static const chickenFeet2 = '/images/menu/chickenFeet2.jpg';
  static const chickenFeet3 = '/images/menu/chickenFeet3.jpg';

  // 掌中宝 / 脆骨
  static const cartilage1 = '/images/menu/cartilage1.jpg';
  static const cartilage2 = '/images/menu/cartilage2.jpg';
  static const cartilage3 = '/images/menu/cartilage3.jpg';

  // 烤鱼
  static const fish1 = '/images/menu/fish1.jpg';
  static const fish2 = '/images/menu/fish2.jpg';
  static const fish3 = '/images/menu/fish3.jpg';
  static const fish4 = '/images/menu/fish4.jpg';

  // 鱿鱼 / 海鲜
  static const squid1 = '/images/menu/squid1.png';
  static const squid2 = '/images/menu/squid2.jpg';
  static const squid3 = '/images/menu/squid3.jpg';
  static const squid4 = '/images/menu/squid4.jpg';

  // 章鱼
  static const octopus1 = '/images/menu/octopus1.jpg';
  static const octopus2 = '/images/menu/octopus2.jpg';
  static const octopus3 = '/images/menu/octopus3.jpg';

  // 韭菜等蔬菜串
  static const chive1 = '/images/menu/chive1.jpg';
  static const chive2 = '/images/menu/chive2.jpg';
  static const chive3 = '/images/menu/chive3.jpg';
  static const chive4 = '/images/menu/chive4.jpg';

  // 茄子
  static const eggplant1 = '/images/menu/eggplant1.jpg';

  // 玉米 / 烤蔬菜
  static const corn1 = '/images/menu/corn1.jpg';
  static const corn2 = '/images/menu/corn2.jpg';
  static const corn3 = '/images/menu/corn3.jpg';
}

import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../features/cart/cart_models.dart';
import '../../features/session/session_models.dart';

/// 本地存储（ADR-0003）：
/// - 会话 `session_{tableCode}`；
/// - 购物车 `cart_{tableCode}`，30 分钟过期；
/// - 最近订单 `lastOrder_{tableCode}`（状态页历史入口）。
class LocalStore {
  LocalStore(this._prefs);

  final SharedPreferences _prefs;

  /// 购物车过期窗口（F-W001 / F-W006：同一桌台 30 分钟内保留）。
  static const cartTtl = Duration(minutes: 30);

  // ---- 会话 ----

  Future<void> writeSession(TableSession session) async {
    await _prefs.setString(
      'session_${session.tableCode}',
      jsonEncode(session.toJson()),
    );
  }

  TableSession? readSession(String tableCode) {
    final raw = _prefs.getString('session_$tableCode');
    if (raw == null) return null;
    try {
      return TableSession.fromJson(jsonDecode(raw) as Map<String, dynamic>);
    } catch (_) {
      return null;
    }
  }

  // ---- 购物车（按桌隔离 + 30 分钟过期）----

  Future<void> writeCart(String tableCode, List<CartLine> lines, DateTime now) async {
    await _prefs.setString(
      'cart_$tableCode',
      jsonEncode({
        'savedAt': now.millisecondsSinceEpoch,
        'lines': lines.map((l) => l.toJson()).toList(),
      }),
    );
  }

  List<CartLine> readCart(String tableCode, DateTime now) {
    final raw = _prefs.getString('cart_$tableCode');
    if (raw == null) return const [];
    try {
      final map = jsonDecode(raw) as Map<String, dynamic>;
      final savedAt = map['savedAt'] as int;
      if (DateTime.fromMillisecondsSinceEpoch(savedAt).isBefore(now.subtract(cartTtl))) {
        // 超过 30 分钟视为新会话，购物车清空（清空前无需提示，F-W001）。
        return const [];
      }
      return (map['lines'] as List)
          .map((e) => CartLine.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (_) {
      return const [];
    }
  }

  Future<void> clearCart(String tableCode) => _prefs.remove('cart_$tableCode');

  /// 网络结果不明的下单请求，保留到服务端结果确定为止。
  String _pendingOrderKey(String tableCode) {
    final tableId = readSession(tableCode)?.tableId;
    return tableId == null ? 'pendingOrder_$tableCode' : 'pendingOrderTable_$tableId';
  }

  Map<String, dynamic>? readPendingOrder(String tableCode) {
    final raw = _prefs.getString(_pendingOrderKey(tableCode));
    if (raw == null) return null;
    try {
      return (jsonDecode(raw) as Map).cast<String, dynamic>();
    } catch (_) {
      return {'corrupt': true};
    }
  }

  Future<void> writePendingOrder(String tableCode, Map<String, dynamic> value) =>
      _prefs.setString(_pendingOrderKey(tableCode), jsonEncode(value));

  Future<void> clearPendingOrder(String tableCode) => _prefs.remove(_pendingOrderKey(tableCode));

  // ---- 用餐方式（进入桌台时选择：dine_in / takeaway，2026-11-02） ----

  String? readDiningMode(String tableCode) =>
      _prefs.getString('mode_$tableCode');

  Future<void> writeDiningMode(String tableCode, String mode) =>
      _prefs.setString('mode_$tableCode', mode);

  // ---- 订单记录（订单页 Tab）----

  /// 每桌保留最近的订单 ID（新单在前，最多 20 条），详情按 ID 逐单拉取。
  static const _maxOrderRecords = 20;

  Future<void> appendOrderId(String tableCode, String orderId) async {
    final ids = readOrderIds(tableCode);
    final next = [orderId, ...ids.where((id) => id != orderId)];
    await _prefs.setStringList(
      'orders_$tableCode',
      next.take(_maxOrderRecords).toList(),
    );
  }

  List<String> readOrderIds(String tableCode) =>
      _prefs.getStringList('orders_$tableCode') ?? const [];

  // ---- 最近订单（菜单页入口）----

  Future<void> writeLastOrder(String tableCode, String orderId) =>
      _prefs.setString('lastOrder_$tableCode', orderId);

  String? readLastOrder(String tableCode) => _prefs.getString('lastOrder_$tableCode');

  Future<void> clearLastOrder(String tableCode) => _prefs.remove('lastOrder_$tableCode');
}

/// SharedPreferences 实例在 main() 中异步初始化后注入（测试用 mock 值覆盖）。
final sharedPrefsProvider = Provider<SharedPreferences>(
  (ref) => throw UnimplementedError('sharedPrefsProvider 必须在 main/测试中 override'),
);

final localStoreProvider = Provider<LocalStore>((ref) => LocalStore(ref.watch(sharedPrefsProvider)));

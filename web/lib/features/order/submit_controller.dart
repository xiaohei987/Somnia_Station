import 'dart:math';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/errors.dart';

import '../../core/storage/local_store.dart';
import '../cart/cart_controller.dart';
import '../cart/cart_models.dart';
import 'order_models.dart';
import 'order_repository.dart';

/// 提交订单状态（F-W008：提交按钮 loading 防重复提交）。
enum SubmitPhase { idle, submitting }

class SubmitController extends FamilyNotifier<SubmitPhase, String> {
  String? _clientOrderNo;
  CartState? _pendingCart;
  int? _pendingDiners;
  String? _pendingNote;
  DiningType? _pendingDiningType;
  String? _pendingToken;
  bool _pendingCorrupt = false;
  @override
  SubmitPhase build(String tableCode) {
    final saved = ref.watch(localStoreProvider).readPendingOrder(tableCode);
    if (saved != null) {
      try {
        _clientOrderNo = saved['clientOrderNo'] as String;
        _pendingToken = saved['tableToken'] as String?;
        _pendingCart = CartState(ready: true, lines: [
          for (final line in saved['lines'] as List)
            CartLine.fromJson((line as Map).cast<String, dynamic>()),
        ]);
        _pendingDiners = saved['diners'] as int?;
        _pendingNote = saved['note'] as String?;
        _pendingDiningType = DiningType.fromValue(saved['diningType'] as String);
      } catch (_) {
        _clearAttempt();
        _pendingCorrupt = true;
      }
    }
    return SubmitPhase.idle;
  }

  bool get isSubmitting => state == SubmitPhase.submitting;
  CartState? get pendingCart => _pendingCart;
  bool get pendingSessionMismatch => _pendingCorrupt || (_pendingCart != null &&
      _pendingToken != ref.read(localStoreProvider).readSession(arg)?.tableToken);

  /// 顾客已联系商家核对后，才允许放弃无法继续的旧会话请求。
  Future<void> clearReconciledAttempt() async {
    if (isSubmitting || !pendingSessionMismatch) return;
    await ref.read(localStoreProvider).clearPendingOrder(arg);
    _clearAttempt();
    ref.notifyListeners();
  }

  void _clearAttempt() {
    _clientOrderNo = null;
    _pendingCart = null;
    _pendingDiners = null;
    _pendingNote = null;
    _pendingDiningType = null;
    _pendingToken = null;
    _pendingCorrupt = false;
  }

  /// 提交订单。成功：清空购物车 + 记录最近订单入口，返回订单；
  /// 失败：抛出原始异常（购物车保留），由 UI 统一提示（F-W008）。
  Future<Order> submit({
    required CartState cart,
    int? diners,
    String? note,
    DiningType diningType = DiningType.dineIn,
  }) async {
    if (isSubmitting) throw StateError('正在提交中');
    if (pendingSessionMismatch) throw StateError('旧会话订单尚未核对');
    final store = ref.read(localStoreProvider);
    var persisted = _clientOrderNo != null;
    if (_clientOrderNo == null) {
      _clientOrderNo = 'c${DateTime.now().microsecondsSinceEpoch}-${Random.secure().nextInt(1 << 30)}';
      _pendingCart = CartState(ready: cart.ready, lines: List.of(cart.lines));
      _pendingDiners = diners;
      _pendingNote = note;
      _pendingDiningType = diningType;
      _pendingToken = store.readSession(arg)?.tableToken;
    }
    final originalCart = _pendingCart!;
    state = SubmitPhase.submitting;
    try {
      if (!persisted) {
        await store.writePendingOrder(arg, {
          'clientOrderNo': _clientOrderNo,
          'tableToken': _pendingToken,
          'lines': originalCart.lines.map((line) => line.toJson()).toList(),
          'diners': _pendingDiners,
          'note': _pendingNote,
          'diningType': _pendingDiningType!.value,
        });
        persisted = true;
      }
      final order = await ref.read(orderRepositoryProvider).submit(
            items: [
              for (final line in originalCart.lines)
                (dishId: line.dishId, skuId: line.skuId, quantity: line.quantity, confirmedPrice: line.unitPrice),
            ],
            diners: _pendingDiners,
            note: _pendingNote,
            diningType: _pendingDiningType!,
            clientOrderNo: _clientOrderNo!,
            tableCode: arg,
          );
      // 成功 → 清空购物车（F-W008）+ 记录订单（订单页 Tab / 最近订单入口）。
      ref.read(cartProvider(arg).notifier).removeOrdered(originalCart.lines);
      await store.writeLastOrder(arg, order.orderId);
      await store.appendOrderId(arg, order.orderId);
      await store.clearPendingOrder(arg);
      _clearAttempt();
      return order;
    } catch (error) {
      // A business rejection is definitive; a transport failure may have
      // committed, so the same attempt must retain its idempotency key.
      final code = errorCodeOf(error);
      if (!persisted || (code != null && code < 5000)) {
        await store.clearPendingOrder(arg);
        _clearAttempt();
      }
      rethrow;
    } finally {
      state = SubmitPhase.idle;
    }
  }
}

final submitProvider =
    NotifierProvider.family<SubmitController, SubmitPhase, String>(SubmitController.new);

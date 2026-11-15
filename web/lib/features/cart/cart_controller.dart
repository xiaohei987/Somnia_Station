import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/storage/local_store.dart';
import '../menu/menu_models.dart';
import 'cart_models.dart';

/// 购物车控制器（F-W006 / ADR-0003 D4）。
///
/// - 按 `cart_{tableCode}` 隔离存储，30 分钟过期；
/// - 同菜品同规格累加，不同规格分行；单菜数量上限 99；
/// - 金额全部整数（分）；所有变更即时落盘。
class CartController extends FamilyNotifier<CartState, String> {
  static const int maxQuantity = 99;

  @override
  CartState build(String tableCode) {
    final store = ref.watch(localStoreProvider);
    final lines = store.readCart(tableCode, DateTime.now());
    return CartState(ready: true, lines: lines);
  }

  LocalStore get _store => ref.read(localStoreProvider);

  void _persist() {
    final tableCode = arg;
    _store.writeCart(tableCode, state.lines, DateTime.now());
  }

  void _update(List<CartLine> lines) {
    state = state.copyWith(lines: lines);
    _persist();
  }

  /// 加购：同 key 累加（上限 99），不同 key 新行。
  void add(Dish dish, Sku? sku) {
    final line = CartLine.fromDish(dish, sku);
    final index = state.lines.indexWhere((l) => l.key == line.key);
    final lines = [...state.lines];
    if (index >= 0) {
      final existing = lines[index];
      if (existing.soldOut || existing.pendingPrice != null) return;
      lines[index] = existing.copyWith(
        quantity: (existing.quantity + 1).clamp(1, maxQuantity),
      );
    } else {
      lines.add(line);
    }
    _update(lines);
  }

  /// 数量 +1（上限 99，售罄项禁止增加）。
  void increment(String key) {
    final index = state.lines.indexWhere((l) => l.key == key);
    if (index < 0) return;
    final line = state.lines[index];
    if (line.soldOut || line.pendingPrice != null || line.quantity >= maxQuantity) return;
    final lines = [...state.lines];
    lines[index] = line.copyWith(quantity: line.quantity + 1);
    _update(lines);
  }

  /// 数量 −1；为 1 时移除该项（F-W006）。
  void decrement(String key) {
    final index = state.lines.indexWhere((l) => l.key == key);
    if (index < 0) return;
    final line = state.lines[index];
    if (line.quantity <= 1) {
      remove(key);
      return;
    }
    final lines = [...state.lines];
    lines[index] = line.copyWith(quantity: line.quantity - 1);
    _update(lines);
  }

  void remove(String key) {
    _update([
      for (final line in state.lines)
        if (line.key != key) line,
    ]);
  }

  /// 一键清空（UI 层做二次确认）。
  void clear() {
    state = state.copyWith(lines: []);
    _store.clearCart(arg);
  }

  /// 只扣除确认成交的原始行；其他后来修改的行继续保留。
  void removeOrdered(List<CartLine> ordered) {
    final next = <CartLine>[];
    for (final line in state.lines) {
      final matches = ordered.where((item) => item.key == line.key && item.unitPrice == line.unitPrice && item.lineId == line.lineId);
      if (matches.isEmpty || line.quantity < matches.first.quantity) {
        next.add(line);
      } else if (line.quantity > matches.first.quantity) {
        next.add(line.copyWith(quantity: line.quantity - matches.first.quantity));
      }
    }
    _update(next);
  }

  void confirmPrice(String key) {
    _update([
      for (final line in state.lines)
        if (line.key == key && !line.soldOut && line.pendingPrice != null)
          line.copyWith(unitPrice: line.pendingPrice, skuId: line.pendingSkuId, clearPendingPrice: true)
        else line,
    ]);
  }

  /// 菜单刷新后同步售罄状态：菜品级 `soldout` → 行内标注「已售罄」。
  void syncWithMenu(MenuData menu) {
    var changed = false;
    final lines = [
      for (final line in state.lines)
        () {
          final dish = menu.dishById[line.dishId];
          // 菜单不再包含该菜品表示它已下架，也不能继续提交或增加。
          var matches = dish?.skus?.where((sku) => sku.skuId == line.skuId).toList() ?? [];
          if (matches.isEmpty && line.optionIds.isNotEmpty) {
            final options = line.optionIds.toSet();
            matches = dish?.skus?.where((sku) => sku.optionIds.length == options.length && sku.optionIds.toSet().containsAll(options)).toList() ?? [];
          }
          if (matches.length > 1) matches = [];
          final changedNames = dish != null && matches.isNotEmpty && matches.first.skuId != line.skuId &&
              CartLine.fromDish(dish, matches.first).specNames.join('\u0000') != line.specNames.join('\u0000');
          final invalidSku = dish != null && (dish.hasSpecs ? matches.isEmpty || changedNames : line.skuId != null);
          final soldOut = dish == null || dish.isSoldout || invalidSku;
          final price = soldOut ? null : (dish.hasSpecs ? matches.first.price : dish.price);
          final replacement = !soldOut && dish.hasSpecs && matches.first.skuId != line.skuId ? matches.first.skuId : null;
          final pending = price != null && (price != line.unitPrice || replacement != null) ? price : null;
          final dishName = dish?.name ?? line.dishName;
          if (soldOut == line.soldOut && pending == line.pendingPrice && replacement == line.pendingSkuId && dishName == line.dishName) return line;
          changed = true;
          return line.copyWith(soldOut: soldOut, pendingPrice: pending, pendingSkuId: replacement, dishName: dishName,
              clearPendingPrice: pending == null, clearPendingSkuId: replacement == null);
        }(),
    ];
    if (changed) _update(lines);
  }
}

final cartProvider =
    NotifierProvider.family<CartController, CartState, String>(CartController.new);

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
    if (line.soldOut || line.quantity >= maxQuantity) return;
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

  /// 菜单刷新后同步售罄状态：菜品级 `soldout` → 行内标注「已售罄」。
  void syncWithMenu(MenuData menu) {
    var changed = false;
    final lines = [
      for (final line in state.lines)
        () {
          final dish = menu.dishById[line.dishId];
          // 菜单不再包含该菜品表示它已下架，也不能继续提交或增加。
          final soldOut = dish == null || dish.isSoldout;
          if (soldOut == line.soldOut) return line;
          changed = true;
          return line.copyWith(soldOut: soldOut);
        }(),
    ];
    if (changed) _update(lines);
  }
}

final cartProvider =
    NotifierProvider.family<CartController, CartState, String>(CartController.new);

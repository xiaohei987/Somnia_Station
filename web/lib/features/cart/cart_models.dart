import '../menu/menu_models.dart';

/// 购物车条目：按「菜品 + 规格组合」（dishId + skuId）分行（F-W006 / F-W014）。
class CartLine {
  const CartLine({
    required this.dishId,
    required this.skuId,
    required this.dishName,
    required this.specNames,
    required this.unitPrice,
    required this.quantity,
    this.soldOut = false,
    this.pendingPrice,
    this.optionIds = const [],
    this.pendingSkuId,
    this.lineId = '',
  });

  final String dishId;

  /// 多规格菜品的销售单元 ID；无规格菜品为 null。
  final String? skuId;
  final String dishName;

  /// 规格名列表（如 ['中辣', '大份']），展示为「水煮鱼（中辣 / 大份）」。
  final List<String> specNames;

  /// 规格实际单价（基准价 + Σ差价），整数（分）。
  final int unitPrice;
  final int quantity;

  /// 菜单刷新后变为售罄（菜品级）：面板标注、禁止增加、提交拦截（F-W006）。
  final bool soldOut;
  /// 最新价格；非空表示顾客尚未确认价格变化。
  final int? pendingPrice;
  final List<String> optionIds;
  final String? pendingSkuId;
  /// 购物车行身份，区分删除后重新加入的同菜品。
  final String lineId;
  static int _nextLineId = 0;
  static String _newLineId() => '${DateTime.now().microsecondsSinceEpoch}-${_nextLineId++}';

  String get key => '$dishId|${skuId ?? ''}';

  String get displayName =>
      specNames.isEmpty ? dishName : '$dishName（${specNames.join(' / ')}）';

  int get subtotal => unitPrice * quantity;

  CartLine copyWith({int? quantity, bool? soldOut, int? unitPrice, int? pendingPrice, String? skuId, String? pendingSkuId, String? dishName, bool clearPendingPrice = false, bool clearPendingSkuId = false}) => CartLine(
        dishId: dishId,
        skuId: skuId ?? this.skuId,
        dishName: dishName ?? this.dishName,
        specNames: specNames,
        unitPrice: unitPrice ?? this.unitPrice,
        quantity: quantity ?? this.quantity,
        soldOut: soldOut ?? this.soldOut,
        pendingPrice: clearPendingPrice ? null : pendingPrice ?? this.pendingPrice,
        optionIds: optionIds,
        pendingSkuId: clearPendingPrice || clearPendingSkuId ? null : pendingSkuId ?? this.pendingSkuId,
        lineId: lineId,
      );

  factory CartLine.fromDish(Dish dish, Sku? sku, {int quantity = 1}) => CartLine(
        dishId: dish.id,
        skuId: sku?.skuId,
        lineId: _newLineId(),
        optionIds: sku?.optionIds ?? const [],
        dishName: dish.name,
        specNames: sku == null
            ? const []
            : [
                for (final group in dish.specs ?? const <SpecGroup>[])
                  for (final option in group.options)
                    if (sku.optionIds.contains(option.id)) option.name,
              ],
        unitPrice: sku?.price ?? dish.price,
        quantity: quantity,
        soldOut: dish.isSoldout,
      );

  factory CartLine.fromJson(Map<String, dynamic> json) => CartLine(
        dishId: json['dishId'] as String,
        skuId: json['skuId'] as String?,
        dishName: json['dishName'] as String,
        specNames: (json['specNames'] as List? ?? const []).cast<String>(),
        unitPrice: (json['unitPrice'] as num).toInt(),
        quantity: (json['quantity'] as num).toInt(),
        soldOut: json['soldOut'] as bool? ?? false,
        pendingPrice: (json['pendingPrice'] as num?)?.toInt(),
        optionIds: (json['optionIds'] as List? ?? const []).cast<String>(),
        pendingSkuId: json['pendingSkuId'] as String?,
        lineId: json['lineId'] as String? ?? _newLineId(),
      );

  Map<String, dynamic> toJson() => {
        'dishId': dishId,
        'skuId': skuId,
        'dishName': dishName,
        'specNames': specNames,
        'unitPrice': unitPrice,
        'quantity': quantity,
        'soldOut': soldOut,
        'pendingPrice': pendingPrice,
        'optionIds': optionIds,
        'pendingSkuId': pendingSkuId,
        'lineId': lineId,
      };
}

/// 购物车状态。
class CartState {
  const CartState({required this.ready, required this.lines});

  const CartState.initial() : this(ready: false, lines: const []);

  final bool ready;
  final List<CartLine> lines;

  CartState copyWith({bool? ready, List<CartLine>? lines}) =>
      CartState(ready: ready ?? this.ready, lines: lines ?? this.lines);

  /// 总数量。
  int get totalCount => lines.fold(0, (sum, l) => sum + l.quantity);

  /// 合计金额（Σ 单价 × 数量，纯整数分，F-W006）。
  int get totalFen => lines.fold(0, (sum, l) => sum + l.subtotal);

  bool get isEmpty => lines.isEmpty;

  bool get hasSoldOut => lines.any((l) => l.soldOut);
  bool get hasPriceChanges => lines.any((l) => l.pendingPrice != null);
}

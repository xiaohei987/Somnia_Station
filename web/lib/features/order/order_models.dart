/// 订单状态枚举（order.md 状态机；MVP 无 pending_pay，客户端仍兼容完整枚举）。
enum OrderStatus {
  pendingPay('pending_pay', '待支付'),
  pendingAccept('pending_accept', '等待商家接单'),
  cooking('cooking', '商家正在制作'),
  completed('completed', '订单已完成，祝您用餐愉快'),
  cancelled('cancelled', '商家已取消订单');

  const OrderStatus(this.value, this.displayText);

  final String value;
  final String displayText;

  static OrderStatus fromValue(String value) => OrderStatus.values.firstWhere(
        (s) => s.value == value,
        orElse: () => OrderStatus.pendingAccept,
      );

  /// 终态：completed / cancelled（到达后停止轮询，ADR-0002）。
  bool get isTerminal => this == OrderStatus.completed || this == OrderStatus.cancelled;
}

/// 用餐方式（F-W015）：MVP 仅 dine_in；takeaway 为 M2。
enum DiningType {
  dineIn('dine_in'),
  takeaway('takeaway');

  const DiningType(this.value);

  final String value;

  String get displayText => this == DiningType.dineIn ? '堂食' : '打包自取';

  static DiningType fromValue(String value) =>
      value == 'takeaway' ? DiningType.takeaway : DiningType.dineIn;
}

class OrderItem {
  const OrderItem({
    required this.dishId,
    required this.skuId,
    required this.name,
    required this.specNames,
    required this.price,
    required this.quantity,
  });

  final String dishId;
  final String? skuId;
  final String name;
  final List<String> specNames;

  /// 成交时规格实际单价（分）。
  final int price;
  final int quantity;

  String get displayName =>
      specNames.isEmpty ? name : '$name（${specNames.join(' / ')}）';

  factory OrderItem.fromJson(Map<String, dynamic> json) => OrderItem(
        dishId: json['dishId'] as String,
        skuId: json['skuId'] as String?,
        name: json['name'] as String,
        specNames: (json['specs'] as List? ?? const []).cast<String>(),
        price: (json['price'] as num).toInt(),
        quantity: (json['quantity'] as num).toInt(),
      );
}

class Order {
  const Order({
    required this.orderId,
    required this.status,
    required this.diningType,
    required this.totalFen,
    required this.items,
    required this.createdAt,
    required this.rejectReason,
    required this.tableName,
    required this.pickupNo,
  });

  final String orderId;
  final OrderStatus status;
  final DiningType diningType;

  /// 合计金额（分），服务端计算。
  final int totalFen;
  final List<OrderItem> items;
  final DateTime createdAt;

  /// 拒单原因：仅 cancelled 且因拒单取消时返回（F-W009）。
  final String? rejectReason;
  final String? tableName;

  /// 取餐号（形如 P-17）：仅打包自取单（F-W015）。
  final String? pickupNo;

  bool get isTakeaway => diningType == DiningType.takeaway;

  factory Order.fromJson(Map<String, dynamic> json) => Order(
        orderId: json['orderId'] as String,
        status: OrderStatus.fromValue(json['status'] as String),
        diningType: DiningType.fromValue((json['diningType'] ?? 'dine_in') as String),
        totalFen: ((json['amount'] as Map)['total'] as num).toInt(),
        items: (json['items'] as List)
            .map((e) => OrderItem.fromJson(e as Map<String, dynamic>))
            .toList(),
        createdAt: DateTime.tryParse(json['createdAt'] as String? ?? '') ?? DateTime.now(),
        rejectReason: json['rejectReason'] as String?,
        tableName: ((json['table'] as Map?)?['name']) as String?,
        pickupNo: json['pickupNo'] as String?,
      );
}

/// 桌台会话模型（接口文档 session.md / table.md）。
class TableSession {
  const TableSession({
    required this.tableToken,
    required this.tableCode,
    required this.tableId,
    required this.tableName,
    required this.storeName,
    required this.storeAnnouncement,
    required this.storeOpen,
    this.tableEnabled = true,
  });

  final String tableToken;
  final String tableCode;
  final String tableId;
  final String tableName;
  final String storeName;
  final String storeAnnouncement;
  final bool storeOpen;
  final bool tableEnabled;

  /// 首屏标题「门店名 · 桌台号」（F-W001）。
  String get title => '$storeName · $tableName';

  factory TableSession.fromJson(Map<String, dynamic> json) {
    final table = json['table'] as Map<String, dynamic>;
    final store = json['store'] as Map<String, dynamic>;
    return TableSession(
      tableToken: json['tableToken'] as String,
      tableCode: json['tableCode'] as String,
      tableId: table['id'] as String,
      tableName: table['name'] as String,
      tableEnabled: table['enabled'] as bool? ?? true,
      storeName: store['name'] as String,
      storeAnnouncement: (store['announcement'] ?? '') as String,
      storeOpen: (store['open'] ?? true) as bool,
    );
  }

  Map<String, dynamic> toJson() => {
        'tableToken': tableToken,
        'tableCode': tableCode,
        'table': {'id': tableId, 'name': tableName, 'enabled': tableEnabled},
        'store': {
          'name': storeName,
          'announcement': storeAnnouncement,
          'open': storeOpen,
        },
      };
}

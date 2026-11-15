import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:dio/dio.dart';

import '../../core/network/api_client.dart';
import 'session_controller.dart';

/// 桌台摘要（GET /api/v1/tables，选桌用）。
class TableSummary {
  const TableSummary({
    required this.code,
    required this.id,
    required this.name,
    required this.occupied,
  });

  final String code;
  final String id;
  final String name;

  /// status = dining（有人用餐）/ idle（空闲）。
  final bool occupied;

  factory TableSummary.fromJson(Map<String, dynamic> json) => TableSummary(
        code: json['code'] as String,
        id: json['id'] as String,
        name: json['name'] as String,
        occupied: (json['status'] as String? ?? 'idle') == 'dining',
      );
}

/// 桌台列表（仅当前桌台会话所属门店；刷新 = invalidate）。
final tablesProvider = FutureProvider.family<List<TableSummary>, String>((ref, tableCode) async {
  final dio = ref.watch(apiClientProvider);
  await ref.watch(sessionProvider(tableCode).future);
  final res = await dio.get<dynamic>('/api/v1/tables', options: Options(extra: {'tableCode': tableCode}));
  final list = (res.data as Map)['tables'] as List;
  return [
    for (final e in list) TableSummary.fromJson((e as Map).cast<String, dynamic>()),
  ];
});

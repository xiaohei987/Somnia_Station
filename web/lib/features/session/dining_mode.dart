import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/storage/local_store.dart';
import '../../core/config/app_config.dart';

/// 用餐方式（进入桌台时选定，2026-11-02 需求）。
enum DiningMode { dineIn, takeaway }

DiningMode? _fromStored(String? raw) => switch (raw) {
      'takeaway' => DiningMode.takeaway,
      'dine_in' => DiningMode.dineIn,
      _ => null,
    };

/// 每桌的用餐方式（family = tableCode）。
///
/// - null = 尚未选择：进入桌台时先弹「堂食 / 打包自取」选择页；
/// - 选择后持久化（`mode_{tableCode}`），刷新 / 重进不再弹（可在餐桌号页切换）。
final diningModeProvider =
    StateProvider.family<DiningMode?, String>((ref, tableCode) {
  if (!ref.watch(appConfigProvider).enableTakeaway) return DiningMode.dineIn;
  return _fromStored(ref.watch(localStoreProvider).readDiningMode(tableCode));
});

/// 设定并持久化某桌的用餐方式。
void setDiningMode(WidgetRef ref, String tableCode, DiningMode mode) {
  if (!ref.read(appConfigProvider).enableTakeaway) mode = DiningMode.dineIn;
  ref.read(diningModeProvider(tableCode).notifier).state = mode;
  ref
      .read(localStoreProvider)
      .writeDiningMode(tableCode, mode == DiningMode.takeaway ? 'takeaway' : 'dine_in');
}

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import '../../core/storage/local_store.dart';
import '../cart/cart_controller.dart';
import '../session/session_controller.dart';
import 'menu_models.dart';

/// 菜单仓库（接口：获取顾客菜单 GET /api/v1/menu）。
class MenuRepository {
  MenuRepository(this._dio);

  final Dio _dio;
  final Map<String, MenuData> _latest = {};
  final Map<String, Future<MenuData>> _inFlight = {};

  Future<MenuData> getMenu(String tableCode) {
    final existing = _inFlight[tableCode];
    if (existing != null) return existing;
    _latest.remove(tableCode);
    final pending = _fetchMenu(tableCode);
    _inFlight[tableCode] = pending;
    return pending.whenComplete(() => _inFlight.remove(tableCode));
  }

  Future<MenuData> _fetchMenu(String tableCode) async {
    final res = await _dio.get<dynamic>('/api/v1/menu', options: Options(extra: {'tableCode': tableCode}));
    final data = MenuData.fromJson((res.data as Map).cast<String, dynamic>());
    _latest[tableCode] = data;
    return data;
  }

  bool isLatest(String tableCode, MenuData data) => identical(_latest[tableCode], data);
}

final menuRepositoryProvider = Provider<MenuRepository>((ref) {
  ref.watch(sharedPrefsProvider); // 确保初始化顺序（存储已就绪）
  return MenuRepository(ref.watch(apiClientProvider));
});

/// 菜单数据控制器（family 参数 = tableCode；数据本身与桌台无关，
/// 会话建立后方可拉取）。命名避开 Flutter 自带的 MenuController。
class MenuDataController extends FamilyAsyncNotifier<MenuData, String> {
  @override
  Future<MenuData> build(String tableCode) async {
    final repository = ref.watch(menuRepositoryProvider);
    final cart = ref.read(cartProvider(tableCode).notifier);
    await ref.watch(sessionProvider(tableCode).future);
    final data = await repository.getMenu(tableCode);
    // 菜单刷新后同步购物车内的售罄状态（F-W006 售罄联动）。
    Future.microtask(() {
      if (repository.isLatest(tableCode, data)) cart.syncWithMenu(data);
    });
    return data;
  }
}

final menuProvider =
    AsyncNotifierProvider.family<MenuDataController, MenuData, String>(MenuDataController.new);

/// 搜索关键词（F-W004；输入去抖在 UI 层处理）。
final menuSearchProvider = StateProvider<String>((ref) => '');

/// 菜品卡片最近一次加购的规格记忆（dishId → skuId）：
/// 卡片步进器「+」优先按上次所选规格直接加购，无记忆时弹出规格面板。
final lastSkuByDishProvider = StateProvider<Map<String, String>>((ref) => {});

/// 关键词过滤结果（名称包含匹配；售罄与下架规则不因搜索改变）。
final menuSearchResultProvider = Provider.family<List<Dish>, String>((ref, tableCode) {
  final query = ref.watch(menuSearchProvider).trim();
  final menu = ref.watch(menuProvider(tableCode)).value;
  if (menu == null || query.isEmpty) return const [];
  return [
    for (final category in menu.categories)
      for (final dish in category.dishes)
        if (dish.name.contains(query)) dish,
  ];
});

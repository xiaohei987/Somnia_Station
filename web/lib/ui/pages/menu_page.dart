import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_config.dart';
import '../../core/errors.dart';
import '../../core/storage/local_store.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/menu/menu_models.dart';
import '../../features/menu/menu_providers.dart';
import '../../features/order/order_models.dart';
import '../../features/order/order_repository.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import '../widgets/call_service_button.dart';
import '../widgets/cart_bar.dart';
import '../widgets/cart_panel.dart';
import '../widgets/dish_card.dart';
import '../widgets/spec_select_sheet.dart';

/// 菜单页（F-W001 扫码进入 + F-W002 分类联动 + F-W003 卡片 + F-W004 搜索）。
class MenuPage extends ConsumerStatefulWidget {
  const MenuPage({super.key, required this.tableCode});

  final String tableCode;

  @override
  ConsumerState<MenuPage> createState() => _MenuPageState();
}

class _MenuPageState extends ConsumerState<MenuPage> {
  @override
  Widget build(BuildContext context) {
    final sessionAsync = ref.watch(sessionProvider(widget.tableCode));
    return AsyncView<TableSession>(
      async: sessionAsync,
      onRetry: () => ref.invalidate(sessionProvider(widget.tableCode)),
      error: (error, retry) {
        // 桌台码无效 / 停用：友好错误页 + 重新扫码（F-W001），不白屏。
        final code = errorCodeOf(error);
        final knownTableIssue =
            code != null && ((code >= 4040 && code <= 4049) || code == 1003);
        return Scaffold(
          appBar: AppBar(),
          body: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(32),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(knownTableIssue ? Icons.storefront : Icons.wifi_off,
                      size: 56, color: Colors.grey),
                  const SizedBox(height: 12),
                  Text(describeError(error), style: const TextStyle(fontSize: 16)),
                  const SizedBox(height: 20),
                  FilledButton.icon(
                    onPressed: () => context.go('/'),
                    icon: const Icon(Icons.qr_code_scanner),
                    label: const Text('重新扫码'),
                  ),
                ],
              ),
            ),
          ),
        );
      },
      data: (session) => _MenuBody(tableCode: widget.tableCode, session: session),
    );
  }
}

class _MenuBody extends ConsumerStatefulWidget {
  const _MenuBody({required this.tableCode, required this.session});

  final String tableCode;
  final TableSession session;

  @override
  ConsumerState<_MenuBody> createState() => _MenuBodyState();
}

class _MenuBodyState extends ConsumerState<_MenuBody> {
  final _scrollController = ScrollController();
  final _searchController = TextEditingController();
  Timer? _searchDebounce;

  /// 各分类在列表内容中的起始偏移（由 item 高度推算，F-W002 联动定位）。
  Map<String, double> _categoryOffsets = const {};
  String _activeCategory = '';
  Order? _activeLastOrder;

  @override
  void initState() {
    super.initState();
    _scrollController.addListener(_onScroll);
    _checkLastOrder();
  }

  @override
  void dispose() {
    _scrollController.removeListener(_onScroll);
    _scrollController.dispose();
    _searchController.dispose();
    _searchDebounce?.cancel();
    super.dispose();
  }

  /// 最近订单入口（F-W009「历史入口」）：进行中订单在菜单页展示 chip。
  Future<void> _checkLastOrder() async {
    final orderId = ref.read(localStoreProvider).readLastOrder(widget.tableCode);
    if (orderId == null) return;
    try {
      final order = await ref.read(orderRepositoryProvider).getOrder(orderId);
      if (!mounted || order.status.isTerminal) return;
      setState(() => _activeLastOrder = order);
    } catch (_) {
      // 入口探测失败静默忽略（不影响点餐主流程）。
    }
  }

  /// 滚动联动（F-W002）：以「当前视口顶部所在的分类」高亮，变化时才 setState。
  void _onScroll() {
    final pixels = _scrollController.hasClients ? _scrollController.offset : 0.0;
    String current = '';
    for (final entry in _categoryOffsets.entries) {
      if (entry.value <= pixels + 40) current = entry.key;
    }
    if (current.isNotEmpty && current != _activeCategory) {
      setState(() => _activeCategory = current);
    }
  }

  void _onSearchChanged(String value) {
    _searchDebounce?.cancel();
    _searchDebounce = Timer(const Duration(milliseconds: 300), () {
      if (mounted) ref.read(menuSearchProvider.notifier).state = value;
    });
  }

  /// 由固定 item 高度推算各分类头偏移（卡片 92 + 上下 padding 8 = 100）。
  Map<String, double> _computeOffsets(MenuData menu) {
    const headerHeight = 40.0;
    const cardHeight = 100.0;
    const emptyHeight = 68.0;
    final offsets = <String, double>{};
    var y = 0.0;
    for (final category in menu.categories) {
      offsets[category.id] = y;
      y += headerHeight +
          category.dishes.length * cardHeight +
          (category.dishes.isEmpty ? emptyHeight : 0);
    }
    return offsets;
  }

  void _tapCategory(String categoryId) {
    final offset = _categoryOffsets[categoryId];
    if (offset == null || !_scrollController.hasClients) return;
    final position = _scrollController.position;
    _scrollController.animateTo(
      offset.clamp(0.0, position.maxScrollExtent),
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeOutCubic,
    );
  }

  void _addDish(Dish dish) {
    if (dish.isSoldout) {
      showToast(context, '该菜品已售罄');
      return;
    }
    if (dish.hasSpecs) {
      // 多规格菜品：先完成规格选择（F-W014）。
      showSpecSelectSheet(context, dish, onAdd: (sku) {
        ref.read(cartProvider(widget.tableCode).notifier).add(dish, sku);
        showToast(context, '已加入购物车');
      });
      return;
    }
    ref.read(cartProvider(widget.tableCode).notifier).add(dish, null);
    showToast(context, '已加入购物车');
  }

  @override
  Widget build(BuildContext context) {
    final menuAsync = ref.watch(menuProvider(widget.tableCode));
    final config = ref.watch(appConfigProvider);
    final searchQuery = ref.watch(menuSearchProvider).trim();

    return Scaffold(
      appBar: AppBar(
        title: Text(widget.session.title),
        actions: [
          if (_activeLastOrder != null)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ActionChip(
                avatar: const Icon(Icons.receipt_long, size: 18),
                label: const Text('订单进度'),
                onPressed: () => context
                    .push('/t/${widget.tableCode}/order/${_activeLastOrder!.orderId}'),
              ),
            ),
        ],
      ),
      floatingActionButton: config.enableCallService
          ? CallServiceButton(tableCode: widget.tableCode)
          : null,
      body: Column(
        children: [
          if (!widget.session.storeOpen)
            Material(
              color: Theme.of(context).colorScheme.errorContainer,
              child: const ListTile(
                dense: true,
                leading: Icon(Icons.store),
                title: Text('门店未营业，仅可浏览菜单',
                    style: TextStyle(fontSize: 13)),
              ),
            ),
          if (widget.session.storeAnnouncement.isNotEmpty)
            Material(
              color: Colors.orange.shade50,
              child: ListTile(
                dense: true,
                leading: const Icon(Icons.campaign, size: 20),
                title: Text(widget.session.storeAnnouncement,
                    style: const TextStyle(fontSize: 13)),
              ),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
            child: TextField(
              controller: _searchController,
              onChanged: _onSearchChanged,
              decoration: InputDecoration(
                isDense: true,
                prefixIcon: const Icon(Icons.search),
                hintText: '搜索菜品',
                suffixIcon: searchQuery.isNotEmpty
                    ? IconButton(
                        icon: const Icon(Icons.clear),
                        onPressed: () {
                          _searchController.clear();
                          ref.read(menuSearchProvider.notifier).state = '';
                        },
                      )
                    : null,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(24)),
              ),
            ),
          ),
          Expanded(
            child: AsyncView<MenuData>(
              async: menuAsync,
              onRetry: () => ref.invalidate(menuProvider(widget.tableCode)),
              loading: () => const LoadingSkeleton(),
              data: (menu) {
                if (menu.isEmpty) {
                  return const Center(child: Text('菜单准备中，敬请期待'));
                }
                if (searchQuery.isNotEmpty) {
                  final results =
                      ref.watch(menuSearchResultProvider(widget.tableCode));
                  if (results.isEmpty) {
                    return const Center(child: Text('没有找到相关菜品，换个关键词试试'));
                  }
                  return ListView.builder(
                    padding: const EdgeInsets.all(12),
                    itemCount: results.length,
                    itemBuilder: (_, i) => DishCard(
                      dish: results[i],
                      onAdd: () => _addDish(results[i]),
                      onOpenDetail: () => context
                          .push('/t/${widget.tableCode}/dish/${results[i].id}'),
                    ),
                  );
                }
                _categoryOffsets = _computeOffsets(menu);
                return _CategoryListView(
                  menu: menu,
                  scrollController: _scrollController,
                  activeCategory: _activeCategory,
                  onCategoryTap: _tapCategory,
                  onAdd: _addDish,
                  onOpenDetail: (dishId) =>
                      context.push('/t/${widget.tableCode}/dish/$dishId'),
                );
              },
            ),
          ),
        ],
      ),
      bottomNavigationBar: CartBar(
        tableCode: widget.tableCode,
        onOpenCart: () => showCartPanel(context, widget.tableCode),
        onCheckout: () => context.push('/t/${widget.tableCode}/confirm'),
      ),
    );
  }
}

/// 左侧分类导航 + 右侧菜品列表（375–430pt 单屏，无横向滚动，F-W002）。
class _CategoryListView extends StatelessWidget {
  const _CategoryListView({
    required this.menu,
    required this.scrollController,
    required this.activeCategory,
    required this.onCategoryTap,
    required this.onAdd,
    required this.onOpenDetail,
  });

  final MenuData menu;
  final ScrollController scrollController;
  final String activeCategory;
  final void Function(String categoryId) onCategoryTap;
  final void Function(Dish dish) onAdd;
  final void Function(String dishId) onOpenDetail;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 88,
          child: Material(
            color: Colors.grey.shade100,
            child: ListView.builder(
              itemCount: menu.categories.length,
              itemBuilder: (_, i) {
                final category = menu.categories[i];
                final selected = category.id == activeCategory;
                return InkWell(
                  onTap: () => onCategoryTap(category.id),
                  child: Container(
                    padding: const EdgeInsets.symmetric(vertical: 18, horizontal: 8),
                    decoration: selected
                        ? const BoxDecoration(
                            border: Border(
                                left: BorderSide(color: Colors.deepOrange, width: 3)))
                        : null,
                    child: Text(
                      category.name,
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: selected ? FontWeight.bold : FontWeight.normal,
                        color: selected ? Colors.deepOrange : Colors.black87,
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
        ),
        Expanded(
          child: ListView.builder(
            controller: scrollController,
            itemCount: _flatCount,
            itemBuilder: (context, index) => _itemAt(index),
          ),
        ),
      ],
    );
  }

  int get _flatCount =>
      menu.categories.fold(0, (n, c) => n + 1 + (c.dishes.isEmpty ? 1 : c.dishes.length));

  Widget _itemAt(int index) {
    var cursor = index;
    for (final category in menu.categories) {
      if (cursor == 0) return _header(category);
      cursor--;
      final dishes = category.dishes;
      if (dishes.isEmpty && cursor == 0) {
        return const Padding(
          padding: EdgeInsets.all(24),
          child: Center(child: Text('该分类暂无菜品', style: TextStyle(color: Colors.grey))),
        );
      }
      if (cursor < dishes.length) {
        final dish = dishes[cursor];
        return Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: DishCard(
            dish: dish,
            onAdd: () => onAdd(dish),
            onOpenDetail: () => onOpenDetail(dish.id),
          ),
        );
      }
      cursor -= dishes.length;
    }
    return const SizedBox.shrink();
  }

  Widget _header(MenuCategory category) {
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
      height: 40,
      alignment: Alignment.centerLeft,
      child: Text(
        category.name,
        style: const TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
      ),
    );
  }
}

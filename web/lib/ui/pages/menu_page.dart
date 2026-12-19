import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_config.dart';
import '../../core/errors.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/menu/menu_models.dart';
import '../../features/menu/menu_providers.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import '../../features/session/dining_mode.dart';
import '../widgets/call_service_button.dart';
import '../widgets/cart_bar.dart';
import '../widgets/cart_panel.dart';
import '../widgets/dish_card.dart';
import '../widgets/empty_state.dart';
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
                  Container(
                    width: 88,
                    height: 88,
                    decoration: const BoxDecoration(
                      color: AppColors.brandSoft,
                      shape: BoxShape.circle,
                    ),
                    child: Icon(
                      knownTableIssue ? Icons.storefront : Icons.wifi_off,
                      size: 40,
                      color: AppColors.brand,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.lg),
                  Text(knownTableIssue ? describeError(error) : '门店信息未同步：${describeError(error)}',
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                          fontSize: 15, color: AppColors.textSecondary)),
                  const SizedBox(height: AppSpacing.xl),
                  FilledButton.icon(
                    onPressed: knownTableIssue ? () => context.go('/') : retry,
                    icon: Icon(knownTableIssue ? Icons.qr_code_scanner : Icons.refresh),
                    label: Text(knownTableIssue ? '重新扫码' : '重试'),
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

  @override
  void initState() {
    super.initState();
    _searchController.text = ref.read(menuSearchProvider);
    _scrollController.addListener(_onScroll);
  }

  @override
  void dispose() {
    _scrollController.removeListener(_onScroll);
    _scrollController.dispose();
    _searchController.dispose();
    _searchDebounce?.cancel();
    super.dispose();
  }

  /// 滚动联动（F-W002）：以「当前视口顶部所在的分类」高亮，变化时才 setState。
  void _onScroll() {
    final pixels = _scrollController.hasClients ? _scrollController.offset : 0.0;
    String current = '';
    for (final entry in _categoryOffsets.entries) {
      if (entry.value <= pixels + 40) current = entry.key;
    }
    // 滚到底时强制选中最后一个分类：末分区不足一屏时，
    // maxScrollExtent 达不到其偏移阈值，按 offset 判定永远差一档。
    if (_scrollController.hasClients &&
        _scrollController.position.maxScrollExtent > 0 &&
        _scrollController.position.maxScrollExtent - pixels <= 1 &&
        _categoryOffsets.isNotEmpty) {
      current = _categoryOffsets.keys.last;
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
      showToast(context, '该菜品已售罄', type: ToastType.error);
      return;
    }
    if (dish.hasSpecs) {
      // 多规格菜品：先完成规格选择（F-W014）。
      showSpecSelectSheet(context, dish, onAdd: (sku) {
        ref.read(cartProvider(widget.tableCode).notifier).add(dish, sku);
        // 记录本次规格：卡片步进器「+」按此规格直接加购（无记忆时再弹面板）。
        ref.read(lastSkuByDishProvider.notifier).state = {
          ...ref.read(lastSkuByDishProvider),
          dish.id: sku.skuId,
        };
        showToast(context, '已加入购物车', type: ToastType.success);
      });
      return;
    }
    ref.read(cartProvider(widget.tableCode).notifier).add(dish, null);
    showToast(context, '已加入购物车', type: ToastType.success);
  }

  @override
  Widget build(BuildContext context) {
    final menuAsync = ref.watch(menuProvider(widget.tableCode));
    final config = ref.watch(appConfigProvider);
    final searchQuery = ref.watch(menuSearchProvider).trim();
    final bottomPadding = config.enableCallService ? _fabClearance : 0.0;

    return Scaffold(
      appBar: AppBar(
        // 打包模式不显示桌号（2026-11-02）：仅门店名。
        title: Text(
          ref.watch(diningModeProvider(widget.tableCode)) ==
                  DiningMode.takeaway
              ? widget.session.storeName
              : widget.session.title,
        ),
      ),
      floatingActionButton: config.enableCallService
          ? CallServiceButton(tableCode: widget.tableCode)
          : null,
      body: Column(
        children: [
          // 2026-12-17：不再向顾客展示「正在同步门店和菜单」提示条——
          // 加载中由主体骨架表达，失败走既有「加载失败 + 重试」（F-W012），避免同步停滞时顾客长时间看到同步文案。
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
              color: AppColors.brandSoft,
              child: ListTile(
                dense: true,
                leading: const Icon(Icons.campaign,
                    size: 20, color: AppColors.brand),
                title: Text(widget.session.storeAnnouncement,
                    style: const TextStyle(
                        fontSize: 13, color: AppColors.brandOnSoft)),
              ),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(
                AppSpacing.md, AppSpacing.sm, AppSpacing.md, AppSpacing.sm),
            child: TextField(
              controller: _searchController,
              onChanged: _onSearchChanged,
              decoration: InputDecoration(
                isDense: true,
                prefixIcon: const Icon(Icons.search,
                    size: 20, color: AppColors.textTertiary),
                hintText: '搜索菜品',
                suffixIcon: searchQuery.isNotEmpty
                    ? IconButton(
                        icon: const Icon(Icons.clear,
                            size: 18, color: AppColors.textTertiary),
                        onPressed: () {
                          _searchDebounce?.cancel();
                          _searchController.clear();
                          ref.read(menuSearchProvider.notifier).state = '';
                        },
                      )
                    : null,
                // 胶囊搜索框（覆盖主题默认 radius 12）。
                border: _searchBorder(BorderSide.none),
                enabledBorder: _searchBorder(BorderSide.none),
                focusedBorder: _searchBorder(
                    const BorderSide(color: AppColors.brand, width: 1.4)),
              ),
            ),
          ),
          Expanded(
            child: AsyncView<MenuData>(
              async: menuAsync,
              onRetry: () => ref.invalidate(menuProvider(widget.tableCode)),
              error: (error, retry) => ErrorRetryView(error: error, onRetry: retry, title: '菜单未同步'),
              loading: () => const LoadingSkeleton(),
              data: (menu) {
                if (menu.isEmpty) {
                  return const EmptyState(
                    icon: Icons.restaurant_menu,
                    title: '菜单准备中，敬请期待',
                  );
                }
                if (searchQuery.isNotEmpty) {
                  final results =
                      ref.watch(menuSearchResultProvider(widget.tableCode));
                  if (results.isEmpty) {
                    return const EmptyState(
                      icon: Icons.search_off,
                      title: '没有找到相关菜品，换个关键词试试',
                    );
                  }
                  return ListView.builder(
                    padding: EdgeInsets.fromLTRB(AppSpacing.md, AppSpacing.md,
                        AppSpacing.md, AppSpacing.md + bottomPadding),
                    itemCount: results.length,
                    itemBuilder: (_, i) => DishCard(
                      tableCode: widget.tableCode,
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
                  tableCode: widget.tableCode,
                  scrollController: _scrollController,
                  activeCategory: _activeCategory,
                  // 呼叫服务悬浮球浮在列表右下角，底部留出高度，末尾卡片的「+」才点得到。
                  bottomPadding: bottomPadding,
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

  OutlineInputBorder _searchBorder(BorderSide side) => OutlineInputBorder(
        borderRadius: BorderRadius.circular(AppRadius.pill),
        borderSide: side,
      );
}

/// 菜单页列表底部为「呼叫服务」悬浮球预留的高度（悬浮球 56 + 下边距 16 + 间距 24）。
const double _fabClearance = 96;

/// 左侧分类导航 + 右侧菜品列表（375–430pt 单屏，无横向滚动，F-W002）。
class _CategoryListView extends StatelessWidget {
  const _CategoryListView({
    required this.menu,
    required this.tableCode,
    required this.scrollController,
    required this.activeCategory,
    required this.bottomPadding,
    required this.onCategoryTap,
    required this.onAdd,
    required this.onOpenDetail,
  });

  final MenuData menu;
  final String tableCode;
  final ScrollController scrollController;
  final String activeCategory;

  /// 菜品列表的底部留白：开启呼叫服务时让出悬浮球的高度，否则为 0。
  final double bottomPadding;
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
            color: AppColors.rail,
            child: ListView.builder(
              padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
              itemCount: menu.categories.length,
              itemBuilder: (_, i) {
                final category = menu.categories[i];
                final selected = category.id == activeCategory ||
                    (activeCategory.isEmpty && i == 0);
                // 选中态 = 白色圆角胶囊 + 橙色加粗文字（替代原 3px 左边框）。
                return InkWell(
                  onTap: () => onCategoryTap(category.id),
                  child: Container(
                    margin: const EdgeInsets.symmetric(
                        horizontal: AppSpacing.sm, vertical: AppSpacing.xs),
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: selected ? AppColors.card : Colors.transparent,
                      borderRadius: BorderRadius.circular(AppRadius.md),
                    ),
                    child: Text(
                      category.name,
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight:
                            selected ? FontWeight.w600 : FontWeight.normal,
                        color: selected
                            ? AppColors.brand
                            : AppColors.textSecondary,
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
            padding: EdgeInsets.only(bottom: bottomPadding),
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
        // 高度需与 _computeOffsets 的 emptyHeight（68）一致，联动定位才准确。
        return const Padding(
          padding: EdgeInsets.all(AppSpacing.xxl),
          child: Center(
              child: Text('该分类暂无菜品',
                  style: TextStyle(color: AppColors.textTertiary))),
        );
      }
      if (cursor < dishes.length) {
        final dish = dishes[cursor];
        return Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: DishCard(
            tableCode: tableCode,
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

  /// 分类头：橙色短条点缀 + 加粗标题（高度 40 供偏移推算用）。
  Widget _header(MenuCategory category) {
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
      height: 40,
      alignment: Alignment.centerLeft,
      child: Row(
        children: [
          Container(
            width: 4,
            height: 14,
            decoration: BoxDecoration(
              color: AppColors.brand,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
          const SizedBox(width: 6),
          Text(
            category.name,
            style: const TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.bold,
                color: AppColors.textPrimary),
          ),
        ],
      ),
    );
  }
}

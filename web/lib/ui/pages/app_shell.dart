import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/errors.dart';
import '../../core/config/app_config.dart';
import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/order/order_list_controller.dart';
import '../../features/order/order_models.dart';
import '../../features/menu/menu_providers.dart';
import '../../features/service_call/checkout.dart';
import '../../features/service_call/service_call.dart';
import '../../features/session/dining_mode.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import '../../features/session/tables.dart';
import '../widgets/app_card.dart';
import '../widgets/empty_state.dart';
import '../widgets/order_status_visual.dart';
import 'home_tab.dart';
import 'menu_page.dart';
import 'scan_guide_page.dart';

/// 应用主壳（用户需求：主页下方三 Tab —— 主页 / 餐桌号 / 订单）。
///
/// - 扫桌台二维码 → `/t/{tableCode}`：带桌台会话进入，主页 Tab 即该桌点单（F-W001 深链不变）；
/// - 扫门店码 / 直接访问 → `/`：无桌台进入主页（引导扫桌台码开始点单）。
class AppShell extends ConsumerStatefulWidget {
  const AppShell({super.key, this.tableCode, this.initialTab = 0});

  /// 为 null 表示尚未绑定桌台（主页引导态）。
  final String? tableCode;

  /// 深链携带 `?tab=` 时落到指定 Tab（BUG-03：子页返回主页 Tab 不再停留在上次页签）。
  final int initialTab;

  @override
  ConsumerState<AppShell> createState() => _AppShellState();
}

class _AppShellState extends ConsumerState<AppShell> with WidgetsBindingObserver {
  int _index = 0;
  Timer? _syncTimer;
  bool _foreground = true;
  bool _initialized = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _index = widget.initialTab;
    _syncTimer = Timer.periodic(const Duration(seconds: 5), (_) {
      if (_foreground) _refreshStoreData();
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_initialized) return;
    _initialized = true;
    _invalidateTable(widget.tableCode);
  }

  void _invalidateTable(String? code) {
    if (code != null) {
      ref.invalidate(sessionProvider(code));
      ref.invalidate(menuProvider(code));
      ref.invalidate(tablesProvider(code));
    }
  }

  @override
  void didUpdateWidget(covariant AppShell oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.tableCode != widget.tableCode ||
        oldWidget.initialTab != widget.initialTab) {
      _index = widget.initialTab;
      _invalidateTable(widget.tableCode);
    }
  }

  void _refreshStoreData() {
    final code = widget.tableCode;
    if (code == null || ref.read(diningModeProvider(code)) == null) return;
    ref.invalidate(sessionProvider(code));
    ref.invalidate(menuProvider(code));
    ref.invalidate(tablesProvider(code));
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (_foreground) _refreshStoreData();
  }

  @override
  void dispose() {
    _syncTimer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  void _select(int index) {
    final code = widget.tableCode;
    // 切到订单 Tab 时刷新列表（覆盖刚提交的新单）；餐桌号 Tab 刷新占用状态。
    if (code != null && index == 2) {
      ref.invalidate(orderListProvider(code));
    }
    if (code != null && index == 1) {
      ref.invalidate(tablesProvider(code));
    }
    setState(() => _index = index);
  }

  @override
  Widget build(BuildContext context) {
    // 子页「再点一些 / 主页」请求回主页页签（home_tab.dart）。
    ref.listen(homeTabRequestProvider, (_, __) => _select(0));
    final code = widget.tableCode;
    // 进入桌台先选择用餐方式（堂食 / 打包自取，2026-11-02 需求）；
    // 已选择过（持久化）则直接进入，可在餐桌号页切换。
    if (code != null &&
        ref.watch(diningModeProvider(code)) == null) {
      return _DiningModeChooser(tableCode: code);
    }
    return Scaffold(
      body: IndexedStack(
        index: _index,
        children: [
          // 主页：有桌台 = 该桌点单；无桌台 = 扫码引导。
          if (code != null) MenuPage(tableCode: code) else const ScanGuidePage(),
          TableInfoTab(tableCode: code, onGoOrder: () => _select(0)),
          OrdersTab(tableCode: code, onGoOrder: () => _select(0)),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: _select,
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.storefront_outlined),
            selectedIcon: Icon(Icons.storefront),
            label: '主页',
          ),
          NavigationDestination(
            icon: Icon(Icons.event_seat_outlined),
            selectedIcon: Icon(Icons.event_seat),
            label: '餐桌号',
          ),
          NavigationDestination(
            icon: Icon(Icons.receipt_long_outlined),
            selectedIcon: Icon(Icons.receipt_long),
            label: '订单',
          ),
        ],
      ),
    );
  }
}

/// 用餐方式选择页（2026-11-02 需求）：扫桌台码进入时先选 堂食 / 打包自取。
/// 堂食 → 正常进入该桌点单；打包自取 → 点单页不显示桌号、不占用桌台。
class _DiningModeChooser extends ConsumerWidget {
  const _DiningModeChooser({required this.tableCode});

  final String tableCode;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(AppSpacing.xxl),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                // 品牌主视觉：橙色渐变圆底。
                Container(
                  width: 96,
                  height: 96,
                  decoration: const BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: [AppColors.brand, AppColors.brandDeep],
                    ),
                    boxShadow: AppShadows.floating,
                  ),
                  child: const Icon(Icons.restaurant_menu,
                      size: 44, color: Colors.white),
                ),
                const SizedBox(height: AppSpacing.lg),
                const Text('请选择用餐方式',
                    style: TextStyle(
                        fontSize: 20,
                        fontWeight: FontWeight.bold,
                        color: AppColors.textPrimary)),
                const SizedBox(height: 6),
                const Text('选择后将进入点餐；之后可在「餐桌号」页随时切换',
                    style: TextStyle(
                        fontSize: 13, color: AppColors.textTertiary)),
                const SizedBox(height: AppSpacing.xxl),
                _ModeOptionCard(
                  icon: Icons.event_seat,
                  iconColor: AppColors.brand,
                  iconBg: AppColors.brandSoft,
                  title: '堂食 · 在本桌用餐',
                  subtitle: '菜品做好后直接送到桌边',
                  onTap: () =>
                      setDiningMode(ref, tableCode, DiningMode.dineIn),
                ),
                const SizedBox(height: AppSpacing.md),
                _ModeOptionCard(
                  icon: Icons.shopping_bag_outlined,
                  iconColor: AppColors.info,
                  iconBg: AppColors.infoSoft,
                  title: '打包自取 · 到取餐口取餐',
                  subtitle: '做好后凭取餐号带走，免等位',
                  onTap: () =>
                      setDiningMode(ref, tableCode, DiningMode.takeaway),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// 用餐方式选项卡（美化新增）：图标 + 标题 + 说明，整卡可点。
class _ModeOptionCard extends StatelessWidget {
  const _ModeOptionCard({
    required this.icon,
    required this.iconColor,
    required this.iconBg,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final Color iconColor;
  final Color iconBg;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      padding: const EdgeInsets.all(AppSpacing.lg),
      onTap: onTap,
      child: Row(
        children: [
          Container(
            width: 48,
            height: 48,
            decoration: BoxDecoration(color: iconBg, shape: BoxShape.circle),
            child: Icon(icon, color: iconColor, size: 24),
          ),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title,
                    style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: AppColors.textPrimary)),
                const SizedBox(height: 2),
                Text(subtitle,
                    style: const TextStyle(
                        fontSize: 12, color: AppColors.textTertiary)),
              ],
            ),
          ),
          const Icon(Icons.chevron_right,
              size: 20, color: AppColors.textTertiary),
        ],
      ),
    );
  }
}

/// 餐桌号 Tab：桌台与门店信息、会话状态、呼叫服务、桌台选择（有人/没人）。
class TableInfoTab extends ConsumerWidget {
  const TableInfoTab({super.key, required this.tableCode, required this.onGoOrder});

  final String? tableCode;
  final VoidCallback onGoOrder;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final code = tableCode;
    if (code == null) {
      return const _NoTablePrompt(hint: '请扫描桌台二维码后选择餐桌');
    }
    return AsyncView<TableSession>(
      async: ref.watch(sessionProvider(code)),
      onRetry: () => ref.invalidate(sessionProvider(code)),
      data: (session) {
        // 打包模式：隐藏桌号（显示「打包自取」），不占用桌台。
        final isTakeaway =
            ref.watch(diningModeProvider(code)) == DiningMode.takeaway;
        return ListView(
        padding: const EdgeInsets.all(AppSpacing.lg),
        children: [
          AppCard(
            padding: const EdgeInsets.all(AppSpacing.xl),
            child: Column(
              children: [
                Text(session.storeName,
                    style: const TextStyle(
                        fontSize: 14, color: AppColors.textTertiary)),
                const SizedBox(height: 6),
                Text(
                  isTakeaway ? '打包自取' : session.tableName,
                  style: TextStyle(
                      fontSize: isTakeaway ? 26 : 34,
                      fontWeight: FontWeight.bold,
                      color:
                          isTakeaway ? AppColors.info : AppColors.textPrimary),
                ),
                const SizedBox(height: 10),
                // 营业状态：软色胶囊 + 状态点。
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: session.storeOpen
                        ? AppColors.successSoft
                        : AppColors.dangerSoft,
                    borderRadius: BorderRadius.circular(AppRadius.pill),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Container(
                        width: 6,
                        height: 6,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: session.storeOpen
                              ? AppColors.success
                              : AppColors.danger,
                        ),
                      ),
                      const SizedBox(width: 5),
                      Text(
                        session.storeOpen ? '营业中' : '门店未营业',
                        style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: session.storeOpen
                                ? AppColors.success
                                : AppColors.danger),
                      ),
                    ],
                  ),
                ),
                if (isTakeaway) ...[
                  const SizedBox(height: AppSpacing.sm),
                  Text('订单完成后凭取餐号到取餐口取餐',
                      style: const TextStyle(
                          fontSize: 12, color: AppColors.textTertiary)),
                ],
              ],
            ),
          ),
          if (!session.tableEnabled)
            const ListTile(leading: Icon(Icons.event_busy), title: Text('该桌台已停用，请联系商家')),
          const SizedBox(height: AppSpacing.md),
          if (session.storeAnnouncement.isNotEmpty)
            Container(
              padding: const EdgeInsets.all(AppSpacing.md),
              decoration: BoxDecoration(
                color: AppColors.brandSoft,
                borderRadius: BorderRadius.circular(AppRadius.md),
              ),
              child: Row(
                children: [
                  const Icon(Icons.campaign,
                      size: 18, color: AppColors.brand),
                  const SizedBox(width: AppSpacing.sm),
                  Expanded(
                      child: Text(session.storeAnnouncement,
                          style: const TextStyle(
                              fontSize: 13,
                              color: AppColors.brandOnSoft))),
                ],
              ),
            ),
          const SizedBox(height: AppSpacing.md),
          Container(
            padding: const EdgeInsets.all(AppSpacing.md),
            decoration: BoxDecoration(
              color: AppColors.fieldFill,
              borderRadius: BorderRadius.circular(AppRadius.md),
            ),
            child: const Row(
              children: [
                Icon(Icons.schedule,
                    size: 16, color: AppColors.textTertiary),
                SizedBox(width: AppSpacing.sm),
                Expanded(
                  child: Text('桌台会话有效 · 30 分钟内重新进入将保留购物车',
                      style: TextStyle(
                          fontSize: 12, color: AppColors.textSecondary)),
                ),
              ],
            ),
          ),
          const SizedBox(height: AppSpacing.xl),
          FilledButton.icon(
            style: FilledButton.styleFrom(
                padding: const EdgeInsets.symmetric(vertical: 14)),
            onPressed: onGoOrder,
            icon: const Icon(Icons.restaurant_menu),
            label: const Text('去点单'),
          ),
          const SizedBox(height: 10),
          if (ref.watch(appConfigProvider).enableCallService) ...[
            _CallServiceAction(tableCode: code),
            const SizedBox(height: 10),
          ],
          // 模式切换（2026-11-02）：打包 ⇄ 堂食，随时可换（购物车保留）。
          if (ref.watch(appConfigProvider).enableTakeaway) TextButton.icon(
            onPressed: () => setDiningMode(
              ref,
              code,
              isTakeaway ? DiningMode.dineIn : DiningMode.takeaway,
            ),
            icon: Icon(
              isTakeaway ? Icons.event_seat : Icons.shopping_bag_outlined,
              size: 18,
            ),
            label: Text(isTakeaway ? '改为堂食 · 在本桌就餐' : '改为打包自取'),
          ),
          TextButton.icon(
            onPressed: () => context.go('/'),
            icon: const Icon(Icons.qr_code_scanner, size: 18),
            label: const Text('重新扫码 / 换桌'),
          ),
          const SizedBox(height: AppSpacing.sm),
          const Divider(),
          const SizedBox(height: AppSpacing.sm),
          // 打包模式不占用桌台：选桌高亮关闭（当前桌仍显示「空闲」）。
          _TablePicker(tableCode: code, highlightCurrent: !isTakeaway),
        ],
      );
      },
    );
  }
}

/// 桌台选择网格（选桌需求，2026-11-02）：显示每桌 有人/没人；
/// 空闲桌可点选进入，有人桌置灰不可选，当前桌高亮标注。
class _TablePicker extends ConsumerWidget {
  const _TablePicker({required this.tableCode, required this.highlightCurrent});

  /// 当前绑定的桌台（用于高亮）。
  final String tableCode;

  /// 是否高亮当前桌（打包模式不占用桌台 → 关闭高亮，该桌显示「空闲」）。
  final bool highlightCurrent;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final async = ref.watch(tablesProvider(tableCode));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            const Text('选择餐桌',
                style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.bold,
                    color: AppColors.textPrimary)),
            const Spacer(),
            IconButton(
              tooltip: '刷新桌台状态',
              icon: const Icon(Icons.refresh,
                  size: 20, color: AppColors.textSecondary),
              onPressed: () => ref.invalidate(tablesProvider(tableCode)),
            ),
          ],
        ),
        AsyncView<List<TableSummary>>(
          async: async,
          onRetry: () => ref.invalidate(tablesProvider(tableCode)),
          loading: () => const Padding(
            padding: EdgeInsets.all(AppSpacing.md),
            child: Center(child: CircularProgressIndicator()),
          ),
          error: (error, retry) => Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('桌台未同步：${describeError(error)}'),
              TextButton(onPressed: retry, child: const Text('重试')),
            ],
          ),
          data: (tables) => Wrap(
            spacing: 10,
            runSpacing: 10,
            children: [
              for (final table in tables)
                _TableTile(
                  table: table,
                  isCurrent: highlightCurrent && table.code == tableCode,
                  onTap: () {
                    if (table.occupied) {
                      showToast(context, '该桌正在用餐，请选择空闲桌台',
                          type: ToastType.error);
                      return;
                    }
                    // 选桌进入 = 堂食（打包模式切换见餐桌号页按钮）。
                    setDiningMode(ref, tableCode, DiningMode.dineIn);
                    setDiningMode(ref, table.code, DiningMode.dineIn);
                    // 选桌进入：等价于扫该桌二维码（F-W001 深链）。
                    context.go('/t/${table.code}');
                  },
                ),
            ],
          ),
        ),
        const SizedBox(height: 6),
        const Text('灰色为正在用餐的桌台，点击空闲桌台即可入座点餐',
            style: TextStyle(fontSize: 11, color: AppColors.textTertiary)),
      ],
    );
  }
}

class _TableTile extends StatelessWidget {
  const _TableTile({
    required this.table,
    required this.isCurrent,
    required this.onTap,
  });

  final TableSummary table;
  final bool isCurrent;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final occupied = table.occupied;
    // 配色：有人 = 灰底禁用感；空闲 = 浅绿底；当前桌 = 白底橙描边加粗。
    final Color bg;
    final Color border;
    final double borderWidth;
    if (isCurrent) {
      bg = AppColors.card;
      border = AppColors.brand;
      borderWidth = 2;
    } else if (occupied) {
      bg = AppColors.fieldFill;
      border = AppColors.divider;
      borderWidth = 1;
    } else {
      bg = AppColors.successSoft;
      border = AppColors.success.withValues(alpha: 0.35);
      borderWidth = 1;
    }
    final statusColor = isCurrent
        ? AppColors.brand
        : occupied
            ? AppColors.textTertiary
            : AppColors.success;
    return Material(
      color: bg,
      borderRadius: BorderRadius.circular(AppRadius.md),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Container(
          width: 78,
          padding: const EdgeInsets.symmetric(vertical: 10),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(AppRadius.md),
            border: Border.all(color: border, width: borderWidth),
          ),
          child: Column(
            children: [
              Text(table.name,
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.bold,
                    color: occupied
                        ? AppColors.textTertiary
                        : AppColors.textPrimary,
                  )),
              const SizedBox(height: AppSpacing.xs),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Container(
                    width: 6,
                    height: 6,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: statusColor,
                    ),
                  ),
                  const SizedBox(width: AppSpacing.xs),
                  Text(
                    isCurrent ? '当前' : (occupied ? '有人' : '空闲'),
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight:
                          isCurrent ? FontWeight.w600 : FontWeight.normal,
                      color: statusColor,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// 呼叫服务（F-W013）：表格页内为通栏按钮形态，与悬浮按钮共用冷却和倒计时。
class _CallServiceAction extends ConsumerStatefulWidget {
  const _CallServiceAction({required this.tableCode});

  final String tableCode;

  @override
  ConsumerState<_CallServiceAction> createState() => _CallServiceActionState();
}

class _CallServiceActionState extends ConsumerState<_CallServiceAction> {
  Timer? _ticker;

  @override
  void initState() {
    super.initState();
    // 悬浮按钮发起的呼叫也在冷却中：进入本页时接着倒计时。
    if (ref.read(serviceCallProvider(widget.tableCode)).cooling) {
      _startCountdown();
    }
  }

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  Future<void> _call() async {
    try {
      await ref.read(serviceCallProvider(widget.tableCode).notifier).call();
      if (!mounted) return;
      showToast(context, '已通知服务员', type: ToastType.success);
      _startCountdown();
    } catch (e) {
      if (mounted) showToast(context, describeError(e), type: ToastType.error);
    }
  }

  /// 冷却是否结束由共享状态的 `cooldownUntil` 决定，这里只负责每秒触发重绘。
  void _startCountdown() {
    _ticker?.cancel();
    _ticker = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      setState(() {});
      if (!ref.read(serviceCallProvider(widget.tableCode)).cooling) timer.cancel();
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(serviceCallProvider(widget.tableCode));
    final cooling = state.cooling;
    return FilledButton.tonalIcon(
      style: FilledButton.styleFrom(
        padding: const EdgeInsets.symmetric(vertical: 14),
        backgroundColor: cooling ? AppColors.fieldFill : null,
        foregroundColor: cooling ? AppColors.textTertiary : null,
      ),
      onPressed: cooling ? null : _call,
      icon: Icon(cooling ? Icons.schedule : Icons.notifications_active,
          size: 18),
      label: Text(
          cooling ? '呼叫冷却中（${state.remainingSeconds} s）' : '呼叫服务员'),
    );
  }
}

/// 订单 Tab：本桌订单列表（本地记录 + 逐单拉详情），点击进订单状态页。
class OrdersTab extends ConsumerWidget {
  const OrdersTab({super.key, required this.tableCode, required this.onGoOrder});

  final String? tableCode;
  final VoidCallback onGoOrder;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final code = tableCode;
    if (code == null) {
      return const _NoTablePrompt(hint: '扫码绑定桌台后，可在这里查看本桌订单');
    }
    final listAsync = ref.watch(orderListProvider(code));
    final orders = listAsync.value ?? const <Order>[];
    // 展示未取消订单总额；实际待收金额由商家结算时的服务端快照决定。
    final totalFen = orders.where((order) => order.status != OrderStatus.cancelled)
        .fold(0, (sum, order) => sum + order.totalFen);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(
              AppSpacing.lg, AppSpacing.lg, AppSpacing.sm, AppSpacing.xs),
          child: Row(
            children: [
              const Text('本桌订单',
                  style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.bold,
                      color: AppColors.textPrimary)),
              const Spacer(),
              IconButton(
                tooltip: '刷新',
                icon: const Icon(Icons.refresh,
                    size: 20, color: AppColors.textSecondary),
                onPressed: () => ref.invalidate(orderListProvider(code)),
              ),
            ],
          ),
        ),
        Expanded(
          child: AsyncView<List<Order>>(
            async: listAsync,
            onRetry: () => ref.invalidate(orderListProvider(code)),
            data: (orders) {
              if (orders.isEmpty) {
                return EmptyState(
                  icon: Icons.receipt_long,
                  title: '还没有订单',
                  subtitle: '点几道喜欢的菜，订单进度会显示在这里',
                  actionLabel: '去点单',
                  onAction: onGoOrder,
                );
              }
              return ListView.separated(
                padding: const EdgeInsets.fromLTRB(
                    AppSpacing.md, AppSpacing.xs, AppSpacing.md, AppSpacing.lg),
                itemCount: orders.length,
                separatorBuilder: (_, __) => const SizedBox(height: AppSpacing.sm),
                itemBuilder: (_, i) {
                  final order = orders[i];
                  final visual = statusVisual(order.status);
                  return AppCard(
                    padding: const EdgeInsets.symmetric(
                        horizontal: AppSpacing.md, vertical: 10),
                    onTap: () =>
                        context.push('/t/$code/order/${order.orderId}'),
                    child: Row(
                      children: [
                        // 状态图标：软色圆底（替代原裸 ListTile leading）。
                        Container(
                          width: 40,
                          height: 40,
                          decoration: BoxDecoration(
                            color: visual.softBg,
                            shape: BoxShape.circle,
                          ),
                          child: Icon(visual.icon, size: 20, color: visual.color),
                        ),
                        const SizedBox(width: AppSpacing.md),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      order.isTakeaway
                                          ? '打包${order.pickupNo != null ? ' · 取餐号 ${order.pickupNo}' : ''} · ${order.items.length} 项'
                                          : '${order.tableName ?? '桌台订单'} · ${order.items.length} 项',
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(
                                          fontSize: 14,
                                          fontWeight: FontWeight.w600,
                                          color: AppColors.textPrimary),
                                    ),
                                  ),
                                  const SizedBox(width: AppSpacing.sm),
                                  // 状态徽章（美化新增，替代原 subtitle 纯文字）。
                                  OrderStatusBadge(status: order.status),
                                ],
                              ),
                              const SizedBox(height: AppSpacing.xs),
                              Text(
                                order.orderId,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                    fontSize: 11,
                                    color: AppColors.textTertiary),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: AppSpacing.sm),
                        Text(
                          formatFen(order.totalFen),
                          style: const TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.bold,
                              color: AppColors.brand),
                        ),
                      ],
                    ),
                  );
                },
              );
            },
          ),
        ),
        // 底部合计栏：每单金额之和 + 结账按钮（呼叫商家结账，2026-11-02）。
        if (!listAsync.hasError && !listAsync.isLoading && orders.isNotEmpty)
          Container(
            padding: const EdgeInsets.fromLTRB(
                AppSpacing.lg, AppSpacing.sm, AppSpacing.md, 10),
            decoration: const BoxDecoration(
              color: AppColors.card,
              border: Border(top: BorderSide(color: AppColors.divider)),
            ),
            child: Row(
              children: [
                Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('共 ${orders.length} 单',
                        style: const TextStyle(
                            fontSize: 11, color: AppColors.textTertiary)),
                    Row(
                      children: [
                        const Text('有效订单合计 ',
                            style: TextStyle(
                                fontSize: 13,
                                color: AppColors.textSecondary)),
                        Text(
                          formatFen(totalFen),
                          style: const TextStyle(
                              fontSize: 17,
                              fontWeight: FontWeight.bold,
                              color: AppColors.brand),
                        ),
                      ],
                    ),
                  ],
                ),
                const Spacer(),
                _CheckoutButton(tableCode: code),
              ],
            ),
          ),
      ],
    );
  }
}

/// 结账按钮（订单页合计栏，2026-11-02）：点击经呼叫服务接口（kind=bill）
/// 呼叫商家前来结账；成功后本会话内标记「已通知结账」并禁用。
class _CheckoutButton extends ConsumerWidget {
  const _CheckoutButton({required this.tableCode});

  final String tableCode;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final checkout = ref.watch(checkoutProvider(tableCode));
    return FilledButton.icon(
      style: FilledButton.styleFrom(
        backgroundColor: checkout.notified ? AppColors.success : null,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      ),
      onPressed: checkout.idle
          ? () async {
              try {
                await ref.read(checkoutProvider(tableCode).notifier).request();
                if (context.mounted) {
                  showToast(context, '已通知商家结账，请稍候',
                      type: ToastType.success);
                }
              } catch (e) {
                if (context.mounted) {
                  showToast(context, describeError(e), type: ToastType.error);
                }
              }
            }
          : null,
      icon: checkout.notifying
          ? const SizedBox(
              width: 14,
              height: 14,
              child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
          : Icon(checkout.notified ? Icons.check_circle : Icons.point_of_sale,
              size: 16),
      label: Text(
        checkout.notifying ? '通知中…' : (checkout.notified ? '已通知结账' : '结账'),
        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.bold),
      ),
    );
  }
}

/// 未绑定桌台的 Tab 提示。
class _NoTablePrompt extends StatelessWidget {
  const _NoTablePrompt({required this.hint});

  final String hint;

  @override
  Widget build(BuildContext context) {
    return EmptyState(icon: Icons.qr_code_scanner, title: hint);
  }
}

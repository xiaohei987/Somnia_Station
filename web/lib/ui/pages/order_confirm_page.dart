import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_config.dart';
import '../../core/errors.dart';
import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/cart/cart_models.dart';
import '../../features/menu/menu_providers.dart';
import '../../features/order/order_models.dart';
import '../../features/order/submit_controller.dart';
import '../../features/session/dining_mode.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';
import 'home_tab.dart';

/// 下单确认页（F-W007）：明细 / 就餐人数 / 备注；M2 提供用餐方式选择（F-W015）；
/// 含售罄菜品或门店未营业时拦截提交。
class OrderConfirmPage extends ConsumerStatefulWidget {
  const OrderConfirmPage({super.key, required this.tableCode});

  final String tableCode;

  @override
  ConsumerState<OrderConfirmPage> createState() => _OrderConfirmPageState();
}

class _OrderConfirmPageState extends ConsumerState<OrderConfirmPage> {
  final _dinersController = TextEditingController();
  final _noteController = TextEditingController();
  // 默认就餐人数取门店配置（BUG-02）：会话就绪后填一次，不覆盖用户输入。
  bool _dinersInitialized = false;
  // 默认用餐方式 = 进入桌台时所选（堂食/打包对话框，2026-11-02）。
  late DiningType _diningType = ref.read(diningModeProvider(widget.tableCode)) ==
          DiningMode.takeaway
      ? DiningType.takeaway
      : DiningType.dineIn;

  @override
  void dispose() {
    _dinersController.dispose();
    _noteController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final sessionAsync = ref.watch(sessionProvider(widget.tableCode));
    return AsyncView<TableSession>(
      async: sessionAsync,
      onRetry: () => ref.invalidate(sessionProvider(widget.tableCode)),
      data: (session) {
        if (!_dinersInitialized) {
          _dinersInitialized = true;
          _dinersController.text = '${session.storeDefaultDiners}';
        }
        return _ConfirmBody(
          tableCode: widget.tableCode,
          session: session,
          dinersController: _dinersController,
          noteController: _noteController,
          diningType: _diningType,
          onDiningTypeChanged: (t) {
            setState(() => _diningType = t);
            // 切换同步回会话模式（菜单标题 / 餐桌号页 / 后续默认值联动）。
            setDiningMode(
              ref,
              widget.tableCode,
              t == DiningType.takeaway
                  ? DiningMode.takeaway
                  : DiningMode.dineIn,
            );
          },
        );
      },
    );
  }
}

class _ConfirmBody extends ConsumerWidget {
  const _ConfirmBody({
    required this.tableCode,
    required this.session,
    required this.dinersController,
    required this.noteController,
    required this.diningType,
    required this.onDiningTypeChanged,
  });

  final String tableCode;
  final TableSession session;
  final TextEditingController dinersController;
  final TextEditingController noteController;
  final DiningType diningType;
  final void Function(DiningType) onDiningTypeChanged;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final cart = ref.watch(cartProvider(tableCode));
    final config = ref.watch(appConfigProvider);
    final submitting = ref.watch(submitProvider(tableCode)) == SubmitPhase.submitting;
    final submitter = ref.read(submitProvider(tableCode).notifier);
    final pending = submitter.pendingCart;
    final needsReconciliation = submitter.pendingSessionMismatch;
    final blocked = needsReconciliation || (pending == null && (!session.storeOpen || !session.tableEnabled || cart.hasSoldOut || cart.hasPriceChanges));

    return Scaffold(
      appBar: AppBar(
        title: const Text('确认订单'),
        actions: [
          IconButton(
            tooltip: '主页',
            icon: const Icon(Icons.home_outlined),
            onPressed: () => goHome(context, tableCode),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(AppSpacing.md),
        children: [
          _ItemsCard(cart: pending ?? cart),
          if (pending != null && !needsReconciliation) ...[
            const SizedBox(height: AppSpacing.md),
            _BlockBanner(icon: Icons.sync_problem, text: '上次提交结果尚未确认，将核查原订单（${formatFen(pending.totalFen)}）'),
          ],
          if (needsReconciliation) ...[
            const SizedBox(height: AppSpacing.md),
            const _BlockBanner(icon: Icons.sync_problem, text: '上次下单结果无法自动核对，请联系商家确认，避免重复下单'),
            TextButton(
              onPressed: () async {
                final confirmed = await showDialog<bool>(context: context, builder: (dialogContext) => AlertDialog(
                  title: const Text('确认已核对订单'),
                  content: const Text('请先向商家确认上次订单是否已创建。确认后才能清除待核查记录并继续点单。'),
                  actions: [
                    TextButton(onPressed: () => Navigator.pop(dialogContext, false), child: const Text('返回')),
                    FilledButton(onPressed: () => Navigator.pop(dialogContext, true), child: const Text('已与商家核对')),
                  ],
                ));
                if (confirmed == true) await submitter.clearReconciledAttempt();
              },
              child: const Text('已联系商家核对'),
            ),
          ],
          if (pending == null && config.enableTakeaway) ...[
            const SizedBox(height: AppSpacing.md),
            _DiningTypeCard(value: diningType, onChanged: onDiningTypeChanged),
          ],
          const SizedBox(height: AppSpacing.md),
          if (pending == null) _FieldsCard(
            dinersController: dinersController,
            noteController: noteController,
            dinersHidden: diningType == DiningType.takeaway, // 打包单不要求人数（F-W015）
          ),
          if (!session.storeOpen) ...[
            const SizedBox(height: AppSpacing.md),
            _BlockBanner(icon: Icons.store, text: '门店未营业，暂时无法下单'),
          ],
          if (!session.tableEnabled) ...[
            const SizedBox(height: AppSpacing.md),
            const _BlockBanner(icon: Icons.event_busy, text: '该桌台已停用，请联系商家'),
          ],
          if (cart.hasSoldOut) ...[
            const SizedBox(height: AppSpacing.md),
            const _BlockBanner(
              icon: Icons.report,
              text: '购物车中含已售罄菜品，请返回购物车移除后再提交',
            ),
          ],
          if (cart.hasPriceChanges) ...[
            const SizedBox(height: AppSpacing.md),
            const _BlockBanner(icon: Icons.price_change, text: '价格已变动，请返回购物车确认新价格'),
          ],
        ],
      ),
      bottomNavigationBar: Container(
        decoration: const BoxDecoration(
          color: AppColors.card,
          border: Border(top: BorderSide(color: AppColors.divider)),
        ),
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(
                AppSpacing.lg, AppSpacing.sm, AppSpacing.lg, AppSpacing.md),
            child: Row(
              children: [
                Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('合计',
                        style: TextStyle(
                            fontSize: 12, color: AppColors.textTertiary)),
                    Text(
                      formatFen((pending ?? cart).totalFen),
                      style: const TextStyle(
                          fontSize: 20,
                          fontWeight: FontWeight.bold,
                          color: AppColors.brand),
                    ),
                  ],
                ),
                const SizedBox(width: AppSpacing.lg),
                Expanded(
                  child: FilledButton(
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                    ),
                    onPressed: blocked || submitting || (cart.isEmpty && pending == null)
                        ? null
                        : () => _submit(context, ref, cart),
                    child: submitting
                        ? const SizedBox(
                            width: 20, height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                        : Text(pending == null || needsReconciliation ? '提交订单' : '核查上次订单'),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _submit(BuildContext context, WidgetRef ref, CartState cart) async {
    // 就餐人数校验：正整数 1–99（打包自取单不要求，F-W007 / F-W015）。
    int? diners;
    if (ref.read(submitProvider(tableCode).notifier).pendingCart == null && diningType != DiningType.takeaway) {
      final raw = dinersController.text.trim();
      final parsed = int.tryParse(raw);
      if (parsed == null || parsed < 1 || parsed > 99) {
        showToast(context, '就餐人数需为 1–99 的整数', type: ToastType.error);
        return;
      }
      diners = parsed;
    }
    try {
      var refreshedCart = cart;
      if (ref.read(submitProvider(tableCode).notifier).pendingCart == null) {
        final menu = await ref.read(menuRepositoryProvider).getMenu(tableCode);
        ref.read(cartProvider(tableCode).notifier).syncWithMenu(menu);
        refreshedCart = ref.read(cartProvider(tableCode));
        if (refreshedCart.hasSoldOut || refreshedCart.hasPriceChanges) {
          if (context.mounted) showToast(context, '菜品或价格已变化，请返回购物车处理', type: ToastType.error);
          return;
        }
      }
      final order = await ref.read(submitProvider(tableCode).notifier).submit(
            cart: refreshedCart,
            diners: diners,
            note: _noteText,
            diningType: diningType,
          );
      if (!context.mounted) return;
      // 成功：跳转订单状态页（替换，避免返回进入已清空的确认页，F-W008）。
      context.pushReplacement('/t/$tableCode/order/${order.orderId}');
    } catch (e) {
      if (!context.mounted) return;
      // 失败：明确提示原因（服务端 message 优先），购物车保留（F-W008）。
      showToast(context, describeError(e), type: ToastType.error);
      if (errorCodeOf(e) == 1008 || errorCodeOf(e) == 1001 || errorCodeOf(e) == 1005) {
        try {
          final menu = await ref.read(menuRepositoryProvider).getMenu(tableCode);
          ref.read(cartProvider(tableCode).notifier).syncWithMenu(menu);
        } catch (_) {
          if (context.mounted) showToast(context, '菜单未同步，请检查网络并重试', type: ToastType.error);
        }
      }
      // 1003 桌台已停用：提示并引导重新扫码（F-W008，回 F-W001 入口页）。
      if (errorCodeOf(e) == 1003) {
        if (context.mounted) context.go('/');
      }
    }
  }

  String get _noteText {
    final text = noteController.text.trim();
    return text.isEmpty ? '' : text; // 备注仅承接规格无法覆盖的自由偏好（F-W014）
  }
}

/// 卡片小节标题（美化新增：图标 + 文案的分区头）。
class _SectionTitle extends StatelessWidget {
  const _SectionTitle({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Icon(icon, size: 16, color: AppColors.brand),
        const SizedBox(width: 6),
        Text(text,
            style: const TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.w600,
                color: AppColors.textPrimary)),
      ],
    );
  }
}

class _ItemsCard extends StatelessWidget {
  const _ItemsCard({required this.cart});

  final CartState cart;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const _SectionTitle(icon: Icons.receipt_long, text: '已选菜品'),
            const SizedBox(height: AppSpacing.xs),
            for (final line in cart.lines)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        line.soldOut
                            ? '${line.displayName}（已售罄）'
                            : line.displayName,
                        style: TextStyle(
                            fontSize: 14,
                            color: line.soldOut
                                ? AppColors.danger
                                : AppColors.textPrimary),
                      ),
                    ),
                    Text(
                      '×${line.quantity}',
                      style: const TextStyle(
                          fontSize: 13, color: AppColors.textTertiary),
                    ),
                    const SizedBox(width: AppSpacing.md),
                    SizedBox(
                      width: 72,
                      child: Text(
                        formatFen(line.subtotal),
                        textAlign: TextAlign.right,
                        style: const TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                            color: AppColors.textPrimary),
                      ),
                    ),
                  ],
                ),
              ),
            const Divider(),
            Row(
              children: [
                Text('共 ${cart.totalCount} 份',
                    style: const TextStyle(
                        fontSize: 13, color: AppColors.textTertiary)),
                const Spacer(),
                const Text('合计 ',
                    style: TextStyle(
                        fontSize: 13, color: AppColors.textSecondary)),
                Text(
                  formatFen(cart.totalFen),
                  style: const TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.bold,
                      color: AppColors.brand),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _DiningTypeCard extends StatelessWidget {
  const _DiningTypeCard({required this.value, required this.onChanged});

  final DiningType value;
  final void Function(DiningType) onChanged;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.md, vertical: AppSpacing.sm),
        child: Row(
          children: [
            const _SectionTitle(icon: Icons.flatware, text: '用餐方式'),
            const Spacer(),
            SegmentedButton<DiningType>(
              segments: const [
                ButtonSegment(value: DiningType.dineIn, label: Text('堂食')),
                ButtonSegment(value: DiningType.takeaway, label: Text('打包自取')),
              ],
              selected: {value},
              onSelectionChanged: (selection) => onChanged(selection.first),
              showSelectedIcon: false,
              style: const ButtonStyle(visualDensity: VisualDensity.compact),
            ),
          ],
        ),
      ),
    );
  }
}

class _FieldsCard extends StatelessWidget {
  const _FieldsCard({
    required this.dinersController,
    required this.noteController,
    required this.dinersHidden,
  });

  final TextEditingController dinersController;
  final TextEditingController noteController;
  final bool dinersHidden;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.md, vertical: AppSpacing.xs),
        child: Column(
          children: [
            if (!dinersHidden)
              Row(
                children: [
                  const _SectionTitle(icon: Icons.groups_2, text: '就餐人数'),
                  const Spacer(),
                  SizedBox(
                    width: 120,
                    child: TextField(
                      controller: dinersController,
                      keyboardType: TextInputType.number,
                      textAlign: TextAlign.right,
                      decoration: const InputDecoration(
                        hintText: '默认 1（选填）',
                        isDense: true,
                      ),
                    ),
                  ),
                ],
              ),
            if (!dinersHidden)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: AppSpacing.sm),
                child: Divider(height: 1),
              ),
            TextField(
              controller: noteController,
              maxLength: 200, // 前端限流（F-W007）
              minLines: 1,
              maxLines: 3,
              decoration: const InputDecoration(
                hintText: '备注：口味外的其他要求（选填，200 字内）',
                counterText: '',
                isDense: true,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _BlockBanner extends StatelessWidget {
  const _BlockBanner({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: AppColors.dangerSoft,
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      child: Row(
        children: [
          Icon(icon, size: 20, color: AppColors.danger),
          const SizedBox(width: AppSpacing.sm),
          Expanded(
            child: Text(text,
                style: const TextStyle(
                    fontSize: 13, color: AppColors.danger, height: 1.4)),
          ),
        ],
      ),
    );
  }
}

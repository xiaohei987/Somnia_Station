import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_config.dart';
import '../../core/errors.dart';
import '../../core/money.dart';
import '../../core/widgets/async_view.dart';
import '../../core/widgets/toast.dart';
import '../../features/cart/cart_controller.dart';
import '../../features/cart/cart_models.dart';
import '../../features/order/order_models.dart';
import '../../features/order/submit_controller.dart';
import '../../features/session/dining_mode.dart';
import '../../features/session/session_controller.dart';
import '../../features/session/session_models.dart';

/// 下单确认页（F-W007）：明细 / 就餐人数 / 备注；M2 提供用餐方式选择（F-W015）；
/// 含售罄菜品或门店未营业时拦截提交。
class OrderConfirmPage extends ConsumerStatefulWidget {
  const OrderConfirmPage({super.key, required this.tableCode});

  final String tableCode;

  @override
  ConsumerState<OrderConfirmPage> createState() => _OrderConfirmPageState();
}

class _OrderConfirmPageState extends ConsumerState<OrderConfirmPage> {
  final _dinersController = TextEditingController(text: '1');
  final _noteController = TextEditingController();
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
      data: (session) => _ConfirmBody(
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
      ),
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
    final blocked = !session.storeOpen || cart.hasSoldOut;

    return Scaffold(
      appBar: AppBar(
        title: const Text('确认订单'),
        actions: [
          IconButton(
            tooltip: '主页',
            icon: const Icon(Icons.home_outlined),
            onPressed: () => context.go('/t/$tableCode'),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(12),
        children: [
          _ItemsCard(cart: cart),
          if (config.enableTakeaway) ...[
            const SizedBox(height: 12),
            _DiningTypeCard(value: diningType, onChanged: onDiningTypeChanged),
          ],
          const SizedBox(height: 12),
          _FieldsCard(
            dinersController: dinersController,
            noteController: noteController,
            dinersHidden: diningType == DiningType.takeaway, // 打包单不要求人数（F-W015）
          ),
          if (!session.storeOpen) ...[
            const SizedBox(height: 12),
            _BlockBanner(icon: Icons.store, text: '门店未营业，暂时无法下单'),
          ],
          if (cart.hasSoldOut) ...[
            const SizedBox(height: 12),
            const _BlockBanner(
              icon: Icons.report,
              text: '购物车中含已售罄菜品，请返回购物车移除后再提交',
            ),
          ],
        ],
      ),
      bottomNavigationBar: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: Row(
            children: [
              Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('合计', style: TextStyle(fontSize: 12, color: Colors.grey.shade600)),
                  Text(
                    formatFen(cart.totalFen),
                    style: const TextStyle(
                        fontSize: 20, fontWeight: FontWeight.bold, color: Colors.deepOrange),
                  ),
                ],
              ),
              const SizedBox(width: 16),
              Expanded(
                child: FilledButton(
                  style: FilledButton.styleFrom(
                    padding: const EdgeInsets.symmetric(vertical: 14),
                  ),
                  onPressed: blocked || submitting || cart.isEmpty
                      ? null
                      : () => _submit(context, ref, cart),
                  child: submitting
                      ? const SizedBox(
                          width: 20, height: 20,
                          child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                      : const Text('提交订单'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _submit(BuildContext context, WidgetRef ref, CartState cart) async {
    // 就餐人数校验：正整数 1–99（打包自取单不要求，F-W007 / F-W015）。
    int? diners;
    if (diningType != DiningType.takeaway) {
      final raw = dinersController.text.trim();
      final parsed = int.tryParse(raw);
      if (parsed == null || parsed < 1 || parsed > 99) {
        showToast(context, '就餐人数需为 1–99 的整数');
        return;
      }
      diners = parsed;
    }
    try {
      final order = await ref.read(submitProvider(tableCode).notifier).submit(
            cart: cart,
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
      showToast(context, describeError(e));
    }
  }

  String get _noteText {
    final text = noteController.text.trim();
    return text.isEmpty ? '' : text; // 备注仅承接规格无法覆盖的自由偏好（F-W014）
  }
}

class _ItemsCard extends StatelessWidget {
  const _ItemsCard({required this.cart});

  final CartState cart;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      elevation: 0,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          children: [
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
                            color: line.soldOut ? Colors.red : Colors.black87),
                      ),
                    ),
                    Text(
                      '×${line.quantity}',
                      style: TextStyle(fontSize: 13, color: Colors.grey.shade600),
                    ),
                    const SizedBox(width: 12),
                    SizedBox(
                      width: 72,
                      child: Text(
                        formatFen(line.subtotal),
                        textAlign: TextAlign.right,
                        style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
                      ),
                    ),
                  ],
                ),
              ),
            const Divider(),
            Row(
              children: [
                Text('共 ${cart.totalCount} 份',
                    style: TextStyle(fontSize: 13, color: Colors.grey.shade600)),
                const Spacer(),
                const Text('合计 ',
                    style: TextStyle(fontSize: 13, color: Colors.grey)),
                Text(
                  formatFen(cart.totalFen),
                  style: const TextStyle(
                      fontSize: 16, fontWeight: FontWeight.bold, color: Colors.deepOrange),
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
      elevation: 0,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: Row(
          children: [
            const Text('用餐方式', style: TextStyle(fontSize: 14)),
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
      elevation: 0,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
        child: Column(
          children: [
            if (!dinersHidden)
              Row(
                children: [
                  const Text('就餐人数', style: TextStyle(fontSize: 14)),
                  const Spacer(),
                  SizedBox(
                    width: 120,
                    child: TextField(
                      controller: dinersController,
                      keyboardType: TextInputType.number,
                      textAlign: TextAlign.right,
                      decoration: const InputDecoration(
                        hintText: '默认 1（选填）',
                        border: InputBorder.none,
                        isDense: true,
                      ),
                    ),
                  ),
                ],
              ),
            if (!dinersHidden) const Divider(height: 1),
            TextField(
              controller: noteController,
              maxLength: 200, // 前端限流（F-W007）
              minLines: 1,
              maxLines: 3,
              decoration: const InputDecoration(
                hintText: '备注：口味外的其他要求（选填，200 字内）',
                border: InputBorder.none,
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
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.errorContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Icon(icon, size: 20, color: Theme.of(context).colorScheme.error),
          const SizedBox(width: 8),
          Expanded(child: Text(text, style: const TextStyle(fontSize: 13))),
        ],
      ),
    );
  }
}

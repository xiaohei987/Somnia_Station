import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/toast.dart';
import '../../features/service_call/service_call.dart';

/// 呼叫服务悬浮按钮（F-W013，P1/M2，AppConfig 可关闭）。
/// 点击 →「已通知服务员」+ 按服务端 cooldownSeconds 倒计时冷却；
/// 冷却内置灰不可点，服务端 1007 兜底（后端 E_COOLDOWN）。
///
/// 2026-11-02 美化：由 FAB.small 塞 11px 文字升级为 extended 形态
/// （图标 + 文案），冷却态展示剩余秒数。
class CallServiceButton extends ConsumerStatefulWidget {
  const CallServiceButton({super.key, required this.tableCode});

  final String tableCode;

  @override
  ConsumerState<CallServiceButton> createState() => _CallServiceButtonState();
}

class _CallServiceButtonState extends ConsumerState<CallServiceButton> {
  Timer? _ticker;
  bool _calling = false;

  @override
  void initState() {
    super.initState();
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
    if (_calling) return;
    setState(() => _calling = true);
    final controller = ref.read(serviceCallProvider(widget.tableCode).notifier);
    try {
      await controller.call();
      if (!mounted) return;
      showToast(context, '已通知服务员', type: ToastType.success);
      _startCountdown();
    } catch (e) {
      if (!mounted) return;
      showToast(context, describeError(e), type: ToastType.error);
    } finally {
      if (mounted) setState(() => _calling = false);
    }
  }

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
    final remainingMs = state.cooldownUntil?.difference(DateTime.now()).inMilliseconds ?? 0;
    final remaining = (remainingMs / 1000).ceil().clamp(0, 86400);
    return FloatingActionButton.extended(
      heroTag: 'call_service_${widget.tableCode}',
      tooltip: '呼叫服务',
      backgroundColor: cooling ? AppColors.fieldFill : AppColors.card,
      foregroundColor: cooling ? AppColors.textTertiary : AppColors.brand,
      elevation: 0,
      highlightElevation: 0,
      extendedPadding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
      onPressed: cooling || _calling ? null : _call,
      icon: Icon(
        cooling ? Icons.schedule : Icons.support_agent,
        size: 20,
      ),
      label: Text(
        cooling ? '$remaining s' : (_calling ? '正在呼叫' : '呼叫服务'),
        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.bold),
      ),
    );
  }
}

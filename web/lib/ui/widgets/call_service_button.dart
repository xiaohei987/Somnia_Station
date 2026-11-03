import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/theme/tokens.dart';
import '../../core/widgets/toast.dart';
import '../../features/service_call/service_call.dart';

/// 呼叫服务悬浮按钮（F-W013，P1/M2，AppConfig 可关闭）。
/// 点击 →「已通知服务员」+ 按服务端 cooldownSeconds 倒计时冷却；
/// 冷却内置灰不可点，服务端 1006 兜底。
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
  int _remaining = 0;

  @override
  void dispose() {
    _ticker?.cancel();
    super.dispose();
  }

  Future<void> _call() async {
    final controller = ref.read(serviceCallProvider(widget.tableCode).notifier);
    try {
      final seconds = await controller.call();
      if (!mounted) return;
      showToast(context, '已通知服务员', type: ToastType.success);
      _startCountdown(seconds);
    } catch (e) {
      if (!mounted) return;
      showToast(context, describeError(e), type: ToastType.error);
    }
  }

  void _startCountdown(int seconds) {
    _ticker?.cancel();
    setState(() => _remaining = seconds);
    _ticker = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      setState(() => _remaining = (_remaining - 1).clamp(0, seconds));
      if (_remaining <= 0) timer.cancel();
    });
  }

  @override
  Widget build(BuildContext context) {
    final cooling = ref.watch(serviceCallProvider(widget.tableCode)).cooling || _remaining > 0;
    return FloatingActionButton.extended(
      heroTag: 'call_service_${widget.tableCode}',
      tooltip: '呼叫服务',
      backgroundColor: cooling ? AppColors.fieldFill : AppColors.card,
      foregroundColor: cooling ? AppColors.textTertiary : AppColors.brand,
      elevation: 0,
      highlightElevation: 0,
      extendedPadding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
      onPressed: cooling ? null : _call,
      icon: Icon(
        cooling ? Icons.schedule : Icons.support_agent,
        size: 20,
      ),
      label: Text(
        cooling ? '$_remaining s' : '呼叫服务',
        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.bold),
      ),
    );
  }
}

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/widgets/toast.dart';
import '../../features/service_call/service_call.dart';

/// 呼叫服务悬浮按钮（F-W013，P1/M2，AppConfig 可关闭）。
/// 点击 →「已通知服务员」+ 按服务端 cooldownSeconds 倒计时冷却；
/// 冷却内置灰不可点，服务端 1006 兜底。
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
      showToast(context, '已通知服务员');
      _startCountdown(seconds);
    } catch (e) {
      if (!mounted) return;
      showToast(context, describeError(e));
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
    return FloatingActionButton.small(
      heroTag: 'call_service_${widget.tableCode}',
      tooltip: '呼叫服务',
      backgroundColor: cooling ? Colors.grey.shade300 : Colors.white,
      foregroundColor: cooling ? Colors.grey : Colors.deepOrange,
      onPressed: cooling ? null : _call,
      child: Text(
        cooling ? '${_remaining}s' : '呼叫',
        style: const TextStyle(fontSize: 11, fontWeight: FontWeight.bold),
      ),
    );
  }
}

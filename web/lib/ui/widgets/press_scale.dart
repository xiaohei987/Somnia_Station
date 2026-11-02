import 'package:flutter/material.dart';

import '../../core/theme/tokens.dart';

/// 按压缩放反馈（2026-11-02 美化需求）：按下缩至 [scale]，松开回弹。
///
/// 此前步进器 / 加购钮 / 购物车图标全是裸 GestureDetector，无任何按压反馈。
/// 实现用 [Listener]（裸指针事件）而非 GestureDetector——不参与手势竞技场，
/// 不抢外层 onTap / InkWell 的手势，纯视觉反馈、不改变命中区域；
/// 手势取消（如滚动接管）时通过 onPointerCancel 复位。
/// 系统开启「减弱动画」时不做缩放（无障碍，pro-rules reduced-motion）。
class PressScale extends StatefulWidget {
  const PressScale({super.key, required this.child, this.scale = 0.9});

  final Widget child;

  /// 按下时的缩放比例。
  final double scale;

  @override
  State<PressScale> createState() => _PressScaleState();
}

class _PressScaleState extends State<PressScale> {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.of(context).disableAnimations) return widget.child;
    return Listener(
      onPointerDown: (_) => setState(() => _pressed = true),
      onPointerUp: (_) => setState(() => _pressed = false),
      onPointerCancel: (_) => setState(() => _pressed = false),
      child: AnimatedScale(
        scale: _pressed ? widget.scale : 1,
        duration: AppMotion.fast,
        curve: Curves.easeOut,
        child: widget.child,
      ),
    );
  }
}

import 'package:flutter/material.dart';

import '../../core/theme/tokens.dart';

/// 统一卡片容器（2026-11-02 美化需求）：白底 + radius 16 + 极浅柔影。
///
/// 此前「手写白卡 + 阴影」在 app_shell / order_status_page 重复出现，
/// 其余卡片全是 elevation 0 的平面 Card——现收敛到本组件统一托起层次。
class AppCard extends StatelessWidget {
  const AppCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(AppSpacing.lg),
    this.margin,
    this.onTap,
    this.borderRadius,
    this.color = AppColors.card,
  });

  final Widget child;
  final EdgeInsetsGeometry? padding;
  final EdgeInsetsGeometry? margin;
  final VoidCallback? onTap;

  /// 覆写圆角（默认 [AppRadius.lg]）。
  final double? borderRadius;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final radius = BorderRadius.circular(borderRadius ?? AppRadius.lg);
    Widget card = Material(
      color: color,
      borderRadius: radius,
      clipBehavior: Clip.antiAlias,
      child: onTap == null
          ? _content()
          : InkWell(onTap: onTap, child: _content()),
    );
    if (margin != null) card = Padding(padding: margin!, child: card);
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: radius,
        boxShadow: AppShadows.card,
      ),
      child: card,
    );
  }

  Widget _content() =>
      padding == null ? child : Padding(padding: padding!, child: child);
}

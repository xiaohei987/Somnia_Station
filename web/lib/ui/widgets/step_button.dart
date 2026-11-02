import 'package:flutter/material.dart';

import '../../core/theme/tokens.dart';

/// 步进圆钮视觉（加购「+」与「−」共用，2026-11-02 美化需求）。
///
/// 只负责外观：filled = 橙底白字「+」，outline = 白底橙描边「−」，
/// 禁用时置灰。手势与命中区域由调用方的 GestureDetector 负责
/// （dish_card 需要在 GestureDetector 上挂测试锚点 key）。
class StepRoundButton extends StatelessWidget {
  const StepRoundButton({
    super.key,
    required this.icon,
    required this.filled,
    required this.enabled,
  });

  final IconData icon;

  /// true = 橙底白图标（加购 / 增）；false = 白底橙描边（减）。
  final bool filled;

  /// 禁用置灰（售罄 / 达到 99 上限 / 不可售组合）。
  final bool enabled;

  /// 视觉直径（命中区另由外层 padding 扩到 ≥40pt）。
  static const double diameter = 26;

  @override
  Widget build(BuildContext context) {
    final Color bg;
    final Color border;
    final Color fg;
    if (!enabled) {
      bg = AppColors.fieldFill;
      border = AppColors.divider;
      fg = AppColors.textTertiary;
    } else if (filled) {
      bg = AppColors.brand;
      border = AppColors.brand;
      fg = Colors.white;
    } else {
      bg = AppColors.card;
      border = AppColors.brand;
      fg = AppColors.brand;
    }
    return Container(
      width: diameter,
      height: diameter,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: bg,
        border: Border.all(color: border),
      ),
      child: Icon(icon, size: 16, color: fg),
    );
  }
}

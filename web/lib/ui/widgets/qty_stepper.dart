import 'package:flutter/material.dart';

import '../../core/theme/tokens.dart';
import 'press_scale.dart';
import 'step_button.dart';

/// 数量步进器：− 数量 +；数量为 1 时点 − 由调用方决定移除（F-W006）。
///
/// 2026-11-02 美化：与 DishCard 步进器共用 [StepRoundButton] 视觉，
/// 触达区扩到 40pt，按压有缩放反馈（此前是 22px 裸 GestureDetector）。
class QtyStepper extends StatelessWidget {
  const QtyStepper({
    super.key,
    required this.quantity,
    required this.onIncrement,
    required this.onDecrement,
    this.incrementDisabled = false,
    this.semanticSubject = '',
  });

  final int quantity;
  final VoidCallback onIncrement;
  final VoidCallback onDecrement;
  final bool incrementDisabled;

  /// 无障碍语境（如菜名）：+/− 按钮的 semantics 标签带上它，
  /// 使屏幕阅读器与 Web semantics DOM（ADR-0004 D7）可区分不同菜品的步进钮。
  final String semanticSubject;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        _stepButton(
          icon: Icons.remove,
          filled: false,
          onTap: onDecrement,
          label: '减少$semanticSubject数量',
        ),
        SizedBox(
          width: 28,
          child: Text(
            '$quantity',
            textAlign: TextAlign.center,
            style: const TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.bold,
              color: AppColors.textPrimary,
            ),
          ),
        ),
        _stepButton(
          icon: Icons.add,
          filled: true,
          enabled: !incrementDisabled,
          onTap: incrementDisabled ? null : onIncrement,
          label: '增加$semanticSubject数量',
        ),
      ],
    );
  }

  /// 圆钮 + 8px 命中区外扩（视觉 26 → 触达 42pt）。
  Widget _stepButton({
    required IconData icon,
    required bool filled,
    bool enabled = true,
    VoidCallback? onTap,
    required String label,
  }) {
    // Semantics(button) 让 GestureDetector 的点按进入 semantics DOM（ADR-0004 D7）。
    return Semantics(
      button: true,
      label: label,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.sm),
          child: PressScale(
            child: StepRoundButton(icon: icon, filled: filled, enabled: enabled),
          ),
        ),
      ),
    );
  }
}

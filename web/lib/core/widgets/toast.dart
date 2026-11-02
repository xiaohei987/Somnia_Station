import 'package:flutter/material.dart';

import '../theme/tokens.dart';

/// Toast 类型（2026-11-02 美化：成功 / 失败提示此前外观完全相同，无图标无区分）。
enum ToastType { info, success, error }

/// 统一 toast（F-W012：动作级请求提示；业务错误优先服务端 message）。
void showToast(
  BuildContext context,
  String message, {
  ToastType type = ToastType.info,
}) {
  // 图标色用浅色变体：SnackBar 底为暖炭色（appTheme.snackBarTheme），
  // 直接用 token 里的饱和功能色对比度不足。
  final (icon, color) = switch (type) {
    ToastType.info => (Icons.info_outline, const Color(0xFF9EC5FF)),
    ToastType.success => (Icons.check_circle, const Color(0xFF7BE0A2)),
    ToastType.error => (Icons.error_outline, const Color(0xFFFFA9AD)),
  };
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(
      duration: const Duration(milliseconds: 1600),
      behavior: SnackBarBehavior.floating,
      content: Row(
        children: [
          Icon(icon, size: 18, color: color),
          const SizedBox(width: AppSpacing.sm),
          Expanded(child: Text(message)),
        ],
      ),
    ));
}

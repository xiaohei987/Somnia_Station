import 'package:flutter/material.dart';

import '../../core/theme/tokens.dart';

/// 菜品图片（F-W003：懒加载 + 占位；2026-11-02 美化：加载渐显）。
///
/// 此前 DishCard / DishDetailPage 各写一份 `Image.network(errorBuilder)`，
/// 加载中直接空白跳变——现统一：加载占位浅底 + 加载完成后 240ms 淡入，
/// 失败 / 空 URL 显示占位图标（布局不塌，F-W003 验收项）。
class DishImage extends StatelessWidget {
  const DishImage({super.key, required this.image, this.borderRadius});

  /// 图片 URL（可为空串，显示占位）。
  final String image;

  /// 传入时对整块内容裁圆角（卡片内嵌图场景）。
  final BorderRadius? borderRadius;

  @override
  Widget build(BuildContext context) {
    final placeholder = const _Placeholder(icon: Icons.restaurant);
    Widget content;
    if (image.isEmpty) {
      content = placeholder;
    } else {
      content = Image.network(
        image,
        fit: BoxFit.cover,
        // 懒加载（进入视口才请求）由 ListView 天然支持，无需额外参数。
        frameBuilder: (context, child, frame, wasSync) {
          // 未解码出首帧前透明，首帧就绪后淡入，避免生硬跳变。
          return AnimatedOpacity(
            opacity: frame == null ? 0 : 1,
            duration: AppMotion.base,
            child: child,
          );
        },
        errorBuilder: (_, __, ___) =>
            const _Placeholder(icon: Icons.broken_image),
      );
    }
    if (borderRadius == null) return content;
    return ClipRRect(borderRadius: borderRadius!, child: content);
  }
}

class _Placeholder extends StatelessWidget {
  const _Placeholder({required this.icon});

  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: AppColors.fieldFill,
      child: Center(
        child: Icon(icon, color: AppColors.textTertiary, size: 32),
      ),
    );
  }
}

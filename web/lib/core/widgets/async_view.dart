import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../errors.dart';
import '../theme/tokens.dart';

/// 异步状态三态视图（F-W012：弱网不白屏 —— 加载骨架 / 错误重试 / 内容）。
///
/// [onRetry] 由调用方提供（通常是 `ref.invalidate(xxxProvider)`）。
class AsyncView<T> extends StatelessWidget {
  const AsyncView({
    super.key,
    required this.async,
    required this.data,
    required this.onRetry,
    this.loading,
    this.error,
  });

  final AsyncValue<T> async;
  final Widget Function(T value) data;

  /// 重试回调（页面级请求失败后的入口）。
  final VoidCallback onRetry;
  final Widget Function()? loading;
  final Widget Function(Object error, VoidCallback retry)? error;

  @override
  Widget build(BuildContext context) {
    // 注意：不要用 async.value（错误态会 rethrow），统一走 when。
    return async.when(
      skipLoadingOnReload: true,
      skipLoadingOnRefresh: true,
      data: data,
      loading: () => loading?.call() ?? const LoadingSkeleton(),
      error: (e, _) {
        final builder = error;
        if (builder != null) return builder(e, onRetry);
        return ErrorRetryView(error: e, onRetry: onRetry);
      },
    );
  }
}

/// 页面级错误态 + 重试按钮（F-W012）。
class ErrorRetryView extends StatelessWidget {
  const ErrorRetryView({super.key, required this.error, required this.onRetry, this.title});

  final Object error;
  final VoidCallback onRetry;
  final String? title;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 80,
              height: 80,
              decoration: const BoxDecoration(
                color: AppColors.dangerSoft,
                shape: BoxShape.circle,
              ),
              child: const Icon(Icons.wifi_off,
                  size: 36, color: AppColors.danger),
            ),
            const SizedBox(height: 16),
            if (title != null) ...[
              Text(title!, textAlign: TextAlign.center,
                  style: const TextStyle(fontWeight: FontWeight.bold)),
              const SizedBox(height: 8),
            ],
            Text(
              describeError(error),
              textAlign: TextAlign.center,
              style: const TextStyle(
                  fontSize: 14, color: AppColors.textSecondary, height: 1.5),
            ),
            const SizedBox(height: 20),
            FilledButton.icon(
              onPressed: onRetry,
              icon: const Icon(Icons.refresh, size: 18),
              label: const Text('重试'),
            ),
          ],
        ),
      ),
    );
  }
}

/// 加载骨架（菜单 / 会话等页面级请求进行中，禁止白屏）。
///
/// 2026-11-02 美化：由 6 个静态灰块升级为「菜品卡形状 + shimmer 扫光」。
/// 扫光延迟 300ms 启动：快路径（请求瞬间返回）不闪烁；
/// 系统开启「减弱动画」时保持静态（pro-rules reduced-motion）。
class LoadingSkeleton extends StatefulWidget {
  const LoadingSkeleton({super.key});

  @override
  State<LoadingSkeleton> createState() => _LoadingSkeletonState();
}

class _LoadingSkeletonState extends State<LoadingSkeleton>
    with SingleTickerProviderStateMixin {
  AnimationController? _controller;
  Timer? _delay;

  @override
  void initState() {
    super.initState();
    // 延迟启动扫光：快路径（请求瞬间返回）不闪烁。
    // MediaQuery 检查放在回调里——initState 中同步访问会抛异常。
    _delay = Timer(const Duration(milliseconds: 300), () {
      if (!mounted) return;
      // 系统开启「减弱动画」时保持静态（无障碍）。
      if (MediaQuery.of(context).disableAnimations) return;
      setState(() {
        _controller = AnimationController(
          vsync: this,
          duration: const Duration(milliseconds: 1400),
        )..repeat();
      });
    });
  }

  @override
  void dispose() {
    // 内容先于 300ms 到达时取消扫光，避免悬挂 Timer。
    _delay?.cancel();
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final rows = ListView.builder(
      padding: const EdgeInsets.all(AppSpacing.lg),
      itemCount: 6,
      itemBuilder: (_, i) => const Padding(
        padding: EdgeInsets.only(bottom: AppSpacing.md),
        child: _SkeletonCard(),
      ),
    );
    final controller = _controller;
    if (controller == null) return rows;
    return AnimatedBuilder(
      animation: controller,
      child: rows, // 列表只建一次，逐帧仅重算 shader。
      builder: (context, rows) {
        final t = Curves.easeInOut.transform(controller.value);
        return ShaderMask(
          blendMode: BlendMode.srcATop,
          shaderCallback: (bounds) {
            // 扫光带随 t 在 [-1, 1] 区间平移。
            final x = (t * 2 - 1) * bounds.width;
            return LinearGradient(
              begin: Alignment.centerLeft,
              end: Alignment.centerRight,
              colors: const [
                Colors.transparent,
                AppColors.skeletonHighlight,
                Colors.transparent,
              ],
              stops: const [0.25, 0.5, 0.75],
              transform: _SlideGradientTransform(x),
            ).createShader(bounds);
          },
          child: rows,
        );
      },
    );
  }
}

/// 将线性渐变整体平移 [dx] 像素（shimmer 扫光位移）。
class _SlideGradientTransform extends GradientTransform {
  const _SlideGradientTransform(this.dx);

  final double dx;

  @override
  Matrix4? transform(Rect bounds, {TextDirection? textDirection}) =>
      Matrix4.translationValues(dx, 0, 0);
}

class _SkeletonCard extends StatelessWidget {
  const _SkeletonCard();

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 92,
      padding: const EdgeInsets.all(AppSpacing.md),
      decoration: BoxDecoration(
        color: AppColors.skeletonBase,
        borderRadius: BorderRadius.circular(AppRadius.lg),
      ),
      child: Row(
        children: [
          // 菜品卡形状：左图 + 两行文字，与真实列表布局一致。
          Container(
            width: 68,
            height: 68,
            decoration: BoxDecoration(
              color: AppColors.skeletonHighlight,
              borderRadius: BorderRadius.circular(AppRadius.md),
            ),
          ),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                FractionallySizedBox(
                  widthFactor: 0.7,
                  child: Container(
                    height: 14,
                    decoration: BoxDecoration(
                      color: AppColors.skeletonHighlight,
                      borderRadius: BorderRadius.circular(4),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                FractionallySizedBox(
                  widthFactor: 0.4,
                  child: Container(
                    height: 12,
                    decoration: BoxDecoration(
                      color: AppColors.skeletonHighlight,
                      borderRadius: BorderRadius.circular(4),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

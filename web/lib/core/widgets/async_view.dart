import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../errors.dart';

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
  const ErrorRetryView({super.key, required this.error, required this.onRetry});

  final Object error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.wifi_off, size: 48, color: Colors.grey),
            const SizedBox(height: 12),
            Text(describeError(error), textAlign: TextAlign.center),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: onRetry,
              icon: const Icon(Icons.refresh),
              label: const Text('重试'),
            ),
          ],
        ),
      ),
    );
  }
}

/// 加载骨架（菜单 / 会话等页面级请求进行中，禁止白屏）。
class LoadingSkeleton extends StatelessWidget {
  const LoadingSkeleton({super.key});

  @override
  Widget build(BuildContext context) {
    return ListView.builder(
      padding: const EdgeInsets.all(16),
      itemCount: 6,
      itemBuilder: (_, i) => const Padding(
        padding: EdgeInsets.only(bottom: 12),
        child: _SkeletonCard(),
      ),
    );
  }
}

class _SkeletonCard extends StatelessWidget {
  const _SkeletonCard();

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 88,
      decoration: BoxDecoration(
        color: Colors.grey.shade200,
        borderRadius: BorderRadius.circular(12),
      ),
    );
  }
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_config.dart';
import '../../core/theme/tokens.dart';

/// 主页（无桌台态）：欢迎页 + 扫桌台码引导（F-W001：tableCode 缺失按引导处理）。
/// 作为 AppShell 的主页 Tab；mock 模式下提供演示入口便于验收。
class ScanGuidePage extends ConsumerWidget {
  const ScanGuidePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final isMock = ref.watch(appConfigProvider).enableMock;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                // 品牌主视觉：橙色渐变圆底 + 扫码图标。
                Container(
                  width: 108,
                  height: 108,
                  decoration: const BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: [AppColors.brand, AppColors.brandDeep],
                    ),
                    boxShadow: AppShadows.floating,
                  ),
                  child: const Icon(Icons.qr_code_scanner,
                      size: 52, color: Colors.white),
                ),
                const SizedBox(height: AppSpacing.xl),
                const Text('欢迎光临',
                    style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.bold,
                        color: AppColors.textPrimary)),
                const SizedBox(height: AppSpacing.sm),
                const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 32),
                  child: Text(
                    '请扫描桌台上的二维码，进入「本桌」点餐',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                        fontSize: 14, color: AppColors.textSecondary, height: 1.6),
                  ),
                ),
                if (isMock) ...[
                  const SizedBox(height: AppSpacing.xxl),
                  Container(
                    margin: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    decoration: BoxDecoration(
                      color: AppColors.card,
                      borderRadius: BorderRadius.circular(AppRadius.lg),
                      boxShadow: AppShadows.card,
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const Row(
                          children: [
                            Icon(Icons.science_outlined,
                                size: 16, color: AppColors.brand),
                            SizedBox(width: 6),
                            Text('演示入口（mock 模式）',
                                style: TextStyle(
                                    fontSize: 12, color: AppColors.textTertiary)),
                          ],
                        ),
                        const SizedBox(height: AppSpacing.md),
                        for (final (code, label) in const [
                          ('t-a1b2c3', '正常桌台（3号桌）'),
                          ('t-closed', '门店未营业'),
                          ('t-stopped', '桌台已停用'),
                          ('badcode', '无效桌台码'),
                          ('t-expired', '会话失效自动重建'),
                        ])
                          Padding(
                            padding: const EdgeInsets.only(bottom: AppSpacing.sm),
                            child: OutlinedButton.icon(
                              onPressed: () => context.go('/t/$code'),
                              icon: const Icon(Icons.table_restaurant_outlined,
                                  size: 16, color: AppColors.brand),
                              label: Text(label,
                                  style: const TextStyle(
                                      fontSize: 13,
                                      color: AppColors.textPrimary)),
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

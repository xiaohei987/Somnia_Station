import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_config.dart';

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
                const Icon(Icons.qr_code_scanner, size: 72, color: Colors.grey),
                const SizedBox(height: 16),
                const Text('欢迎光临',
                    style:
                        TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
                const SizedBox(height: 8),
                const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 32),
                  child: Text(
                    '请扫描桌台上的二维码，进入「本桌」点餐',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Colors.grey),
                  ),
                ),
                if (isMock) ...[
                  const SizedBox(height: 32),
                  const Text('演示入口（mock 模式）',
                      style: TextStyle(color: Colors.grey)),
                  const SizedBox(height: 8),
                  for (final (code, label) in const [
                    ('t-a1b2c3', '正常桌台（3号桌）'),
                    ('t-closed', '门店未营业'),
                    ('t-stopped', '桌台已停用'),
                    ('badcode', '无效桌台码'),
                    ('t-expired', '会话失效自动重建'),
                  ])
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 4),
                      child: OutlinedButton(
                        onPressed: () => context.go('/t/$code'),
                        child: Text(label),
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

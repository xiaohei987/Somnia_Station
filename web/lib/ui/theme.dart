import 'package:flutter/material.dart';

import '../core/theme/tokens.dart';

export '../core/theme/tokens.dart';

/// 应用主题：移动端优先（375–430pt 单屏），Material 3。
///
/// 2026-11-02 美化需求：基于 [AppColors] token 全面品牌化——此前本文件仅 9 行，
/// 按钮 / 输入框 / 卡片 / 底栏 / Chip 全部吃 M3 默认样式，且种子色（#D84315）
/// 与业务代码硬编码的 deepOrange（#FF5722）双轨不一致；现统一收敛到 token。
final ThemeData appTheme = _buildTheme();

ThemeData _buildTheme() {
  final scheme = ColorScheme.fromSeed(
    seedColor: AppColors.brand,
  ).copyWith(
    primary: AppColors.brand,
    onPrimary: Colors.white,
    secondary: AppColors.brand,
    surface: AppColors.card,
    onSurface: AppColors.textPrimary,
    error: AppColors.danger,
  );

  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: AppColors.bg,
    splashFactory: InkRipple.splashFactory,

    // ── 文字 ────────────────────────────────────────────────
    // 中文走系统回退字体（不打包字体文件，守住扫码→菜单 ≤3s 的首屏预算）。
    textTheme: const TextTheme(
      headlineSmall: TextStyle(
          fontSize: 22, fontWeight: FontWeight.bold, color: AppColors.textPrimary),
      titleLarge: TextStyle(
          fontSize: 18, fontWeight: FontWeight.bold, color: AppColors.textPrimary),
      titleMedium: TextStyle(
          fontSize: 16, fontWeight: FontWeight.w600, color: AppColors.textPrimary),
      titleSmall: TextStyle(
          fontSize: 14, fontWeight: FontWeight.w600, color: AppColors.textPrimary),
      bodyLarge: TextStyle(
          fontSize: 15, color: AppColors.textPrimary, height: 1.4),
      bodyMedium: TextStyle(
          fontSize: 14, color: AppColors.textPrimary, height: 1.45),
      bodySmall: TextStyle(
          fontSize: 12, color: AppColors.textSecondary, height: 1.4),
      labelLarge: TextStyle(
          fontSize: 14, fontWeight: FontWeight.w600, color: AppColors.textPrimary),
      labelMedium: TextStyle(fontSize: 12, color: AppColors.textSecondary),
      labelSmall: TextStyle(fontSize: 11, color: AppColors.textTertiary),
    ),

    // ── 导航栏（AppBar） ─────────────────────────────────────
    appBarTheme: const AppBarTheme(
      centerTitle: true,
      elevation: 0,
      scrolledUnderElevation: 0,
      backgroundColor: AppColors.bg,
      foregroundColor: AppColors.textPrimary,
      surfaceTintColor: Colors.transparent,
      titleTextStyle: TextStyle(
        fontSize: 17,
        fontWeight: FontWeight.w600,
        color: AppColors.textPrimary,
      ),
    ),

    // ── 卡片（全局统一：白底 / radius 16 / 平面，投影由 AppCard 按需叠加） ──
    cardTheme: CardThemeData(
      elevation: 0,
      color: AppColors.card,
      surfaceTintColor: Colors.transparent,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.lg),
      ),
    ),

    // ── 按钮（胶囊形，高度 ≥44pt 触达标准） ───────────────────
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: AppColors.brand,
        foregroundColor: Colors.white,
        disabledBackgroundColor: AppColors.fieldFill,
        disabledForegroundColor: AppColors.textTertiary,
        minimumSize: const Size(0, 46),
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.xl),
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
        shape: const StadiumBorder(),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: AppColors.textPrimary,
        minimumSize: const Size(0, 46),
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
        textStyle: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
        side: const BorderSide(color: AppColors.divider),
        shape: const StadiumBorder(),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: AppColors.brand,
        textStyle: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
      ),
    ),

    // ── 输入框（浅灰填充 + 聚焦橙描边；搜索框在页内覆写胶囊圆角） ──
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: AppColors.fieldFill,
      hintStyle: const TextStyle(color: AppColors.textTertiary, fontSize: 14),
      contentPadding:
          const EdgeInsets.symmetric(horizontal: AppSpacing.md, vertical: 12),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
        borderSide: BorderSide.none,
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
        borderSide: BorderSide.none,
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
        borderSide: const BorderSide(color: AppColors.brand, width: 1.4),
      ),
    ),

    // ── 底部弹层（圆角 + 自带拖拽把手，弹层内不再手画） ─────────
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: AppColors.card,
      surfaceTintColor: Colors.transparent,
      showDragHandle: true,
      dragHandleColor: AppColors.divider,
      dragHandleSize: Size(36, 4),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(AppRadius.xl)),
      ),
      modalBarrierColor: Color(0x33000000),
    ),

    // ── 底部导航（M3 NavigationBar 品牌化） ────────────────────
    navigationBarTheme: NavigationBarThemeData(
      height: 60,
      backgroundColor: AppColors.card,
      surfaceTintColor: Colors.transparent,
      indicatorColor: AppColors.brandSoft,
      elevation: 0,
      labelTextStyle: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return TextStyle(
          fontSize: 11,
          fontWeight: selected ? FontWeight.w600 : FontWeight.normal,
          color: selected ? AppColors.brand : AppColors.textSecondary,
        );
      }),
      iconTheme: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return IconThemeData(
          size: 24,
          color: selected ? AppColors.brand : AppColors.textSecondary,
        );
      }),
    ),

    // ── Chip（规格选项选中 = 橙底橙字，替换原 secondaryContainer 默认） ──
    chipTheme: const ChipThemeData(
      selectedColor: AppColors.brandSoft,
      secondaryLabelStyle: TextStyle(
          fontSize: 13, fontWeight: FontWeight.w600, color: AppColors.brandOnSoft),
      labelStyle: TextStyle(fontSize: 13, color: AppColors.textPrimary),
      side: BorderSide(color: AppColors.divider),
      shape: StadiumBorder(),
    ),

    // ── 分段按钮（堂食 / 打包） ───────────────────────────────
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: ButtonStyle(
        side: const WidgetStatePropertyAll(BorderSide(color: AppColors.divider)),
        backgroundColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) return AppColors.brandSoft;
          return Colors.transparent;
        }),
        foregroundColor: WidgetStateProperty.resolveWith((states) {
          if (states.contains(WidgetState.selected)) return AppColors.brandOnSoft;
          return AppColors.textSecondary;
        }),
        textStyle: const WidgetStatePropertyAll(
          TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
        ),
      ),
    ),

    // ── 提示 / 弹窗 / 其他 ────────────────────────────────────
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: AppColors.cartBar,
      contentTextStyle: const TextStyle(
          fontSize: 13, color: Colors.white, fontWeight: FontWeight.w500),
      shape: const StadiumBorder(),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: AppColors.card,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.xl),
      ),
      titleTextStyle: const TextStyle(
          fontSize: 17, fontWeight: FontWeight.bold, color: AppColors.textPrimary),
    ),
    dividerTheme: const DividerThemeData(
      color: AppColors.divider,
      thickness: 1,
      space: 1,
    ),
    floatingActionButtonTheme: FloatingActionButtonThemeData(
      backgroundColor: AppColors.card,
      foregroundColor: AppColors.brand,
      elevation: 0,
      shape: const StadiumBorder(),
    ),
    progressIndicatorTheme: const ProgressIndicatorThemeData(
      color: AppColors.brand,
      linearTrackColor: AppColors.fieldFill,
    ),
    radioTheme: const RadioThemeData(fillColor: WidgetStatePropertyAll(AppColors.brand)),
  );
}

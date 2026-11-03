import 'package:flutter/material.dart';

/// 设计 token（2026-11-02 美化需求）：颜色 / 圆角 / 间距 / 阴影 / 动效时长的
/// **唯一取值来源**，业务代码禁止再内联魔法值（此前 deepOrange 硬编码散落 10+ 文件）。
///
/// 色板基调：「暖橙食欲风」——延续既有主色 deepOrange（#FF5722），
/// 配暖米白背景与柔和投影（PRD §6：主题色未来跟随门店接口，本表为默认皮肤）。
abstract final class AppColors {
  // ── 品牌橙 ──────────────────────────────────────────────
  /// 主品牌橙（= Material deepOrange 500，延续既有代码取值）。
  static const Color brand = Color(0xFFFF5722);

  /// 深橙：按压态 / 渐变收尾端。
  static const Color brandDeep = Color(0xFFE64A19);

  /// 浅橙底：公告条、支付指引、选中胶囊底色。
  static const Color brandSoft = Color(0xFFFFF1EA);

  /// 橙色文字在浅橙底上的正文色（对比度 ≥4.5:1）。
  static const Color brandOnSoft = Color(0xFFB5370F);

  // ── 功能色（成对提供：前景 / 浅底） ────────────────────────
  /// 成功（营业中 / 空闲桌 / 已完成）。
  static const Color success = Color(0xFF16A34A);
  static const Color successSoft = Color(0xFFE7F6EE);

  /// 警示（待接单状态）。
  static const Color warning = Color(0xFFD97706);
  static const Color warningSoft = Color(0xFFFEF3E2);

  /// 危险（拒单 / 已售罄价签 / 拦截提示兜底）。
  static const Color danger = Color(0xFFE5484D);
  static const Color dangerSoft = Color(0xFFFBEBEC);

  /// 信息（打包取餐号）。
  static const Color info = Color(0xFF3B82F6);
  static const Color infoSoft = Color(0xFFEAF1FD);

  // ── 中性色（暖灰基调） ───────────────────────────────────
  /// 页面背景（暖米白，衬托白色卡片）。
  static const Color bg = Color(0xFFF7F4F0);

  /// 卡片 / 面板底色。
  static const Color card = Colors.white;

  /// 一级正文（近黑暖调）。
  static const Color textPrimary = Color(0xFF24201C);

  /// 二级文字（价格说明 / 描述 / 月销）。
  static const Color textSecondary = Color(0xFF6F6A64);

  /// 三级文字（提示 / 占位 / 订单号）。
  static const Color textTertiary = Color(0xFFA39D96);

  /// 分割线 / 描边。
  static const Color divider = Color(0xFFEFEAE4);

  /// 输入框 / 骨架底等浅灰填充。
  static const Color fieldFill = Color(0xFFF4F1EC);

  /// 左侧分类栏底色。
  static const Color rail = Color(0xFFF1EDE7);

  /// 购物车栏深底（暖炭色，与橙色结算钮对比）。
  static const Color cartBar = Color(0xFF2B2724);

  /// 深色底上的次级文字。
  static const Color onDarkMuted = Color(0xFFB9B3AC);

  /// 遮罩（售罄蒙层，延续既有取值）。
  static const Color scrimSoldout = Color(0x66000000);

  // ── 骨架屏 ─────────────────────────────────────────────
  static const Color skeletonBase = Color(0xFFECE7E1);
  static const Color skeletonHighlight = Color(0xFFFAF7F3);
}

/// 圆角 token。
abstract final class AppRadius {
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 20;

  /// 胶囊（按钮 / 搜索框 / 徽标）。
  static const double pill = 999;
}

/// 间距 token（4pt 节奏）。
abstract final class AppSpacing {
  static const double xs = 4;
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 20;
  static const double xxl = 24;
}

/// 阴影 token（低强度柔影，避免 M3 默认 elevation 的重投影）。
abstract final class AppShadows {
  /// 列表卡片：极浅投影，仅用于把白卡从米白背景上托起。
  static const List<BoxShadow> card = [
    BoxShadow(color: Color(0x0F231F1C), blurRadius: 10, offset: Offset(0, 2)),
  ];

  /// 悬浮元素（购物车栏 / 呼叫按钮）。
  static const List<BoxShadow> floating = [
    BoxShadow(color: Color(0x1F231F1C), blurRadius: 18, offset: Offset(0, 6)),
  ];
}

/// 动效时长 token（微交互统一节奏）。
abstract final class AppMotion {
  /// 按压缩放 / 小控件状态切换。
  static const Duration fast = Duration(milliseconds: 120);

  /// 页面 / 面板转场。
  static const Duration base = Duration(milliseconds: 220);
}

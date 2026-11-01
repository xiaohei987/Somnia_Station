import 'package:flutter/material.dart';

/// 应用主题：移动端优先（375–430pt 单屏），Material 3。
final ThemeData appTheme = ThemeData(
  useMaterial3: true,
  colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFFD84315)),
  appBarTheme: const AppBarTheme(centerTitle: true),
  snackBarTheme: const SnackBarThemeData(behavior: SnackBarBehavior.floating),
);

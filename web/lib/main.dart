import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_web_plugins/url_strategy.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app.dart';
import 'core/storage/local_store.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // 桌台码深链 `/t/{tableCode}` 用路径 URL（ADR-0003 D1）。
  usePathUrlStrategy();
  // 启用 semantics（ADR-0004 D7）：CanvasKit 下产生可查询 DOM，
  // 供自动化（ui_test.py）断言与屏幕阅读器使用；仅 Web 启用，避免额外开销。
  if (kIsWeb) {
    SemanticsBinding.instance.ensureSemantics();
  }
  // shared_preferences 实例注入（ADR-0001 D4：会话与购物车本地存储）。
  final prefs = await SharedPreferences.getInstance();
  runApp(ProviderScope(
    overrides: [sharedPrefsProvider.overrideWithValue(prefs)],
    child: const SomniaApp(),
  ));
}

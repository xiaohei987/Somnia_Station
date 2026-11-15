/// 应用配置：来自编译期 --dart-define，见 AGENTS.md「构建命令」。
///
/// - API 地址策略（ADR-0004 D4）：`API_BASE_URL` 为空时同源直连
///   （后端同源托管构建产物，换部署地址无需重新构建）；
///   仅当 `API_MOCK=true` 才启用内置 mock 演示模式（无后端全流程演示/验收）。
/// - 本地 `flutter run -d chrome` 调试需显式传
///   `--dart-define=API_BASE_URL=http://127.0.0.1:8000`（开发服务器端口 ≠ 后端端口）。
/// - 两个 M2 特性开关默认开启以保证全部 spec 功能可验收；
///   发布 M1 口径的包时置 false（F-W013 仅预留入口 / F-W015 不展示用餐方式）。
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

class AppConfig {
  const AppConfig({
    required this.baseUrl,
    required this.pollInterval,
    required this.enableTakeaway,
    required this.enableCallService,
    this.forceMock = false,
  });

  static const _rawPollMs = int.fromEnvironment('POLL_INTERVAL_MS', defaultValue: 5000);

  /// 轮询间隔（ADR-0002：5s，可配 5–10s，越界取边界值）。
  static const _pollMs = _rawPollMs < 5000
      ? 5000
      : (_rawPollMs > 10000 ? 10000 : _rawPollMs);

  static const AppConfig fromEnvironment = AppConfig(
    baseUrl: String.fromEnvironment('API_BASE_URL', defaultValue: ''),
    pollInterval: Duration(milliseconds: _pollMs),
    enableTakeaway: bool.fromEnvironment('FLAG_TAKEAWAY', defaultValue: true),
    enableCallService: bool.fromEnvironment('FLAG_CALL_SERVICE', defaultValue: true),
    forceMock: bool.fromEnvironment('API_MOCK', defaultValue: false),
  );

  /// API base URL；为空 = 同源直连（ADR-0004 D4），请求按相对路径打到当前 origin。
  final String baseUrl;

  /// 订单状态轮询间隔（ADR-0002：5s，可配 5–10s）。
  final Duration pollInterval;

  /// F-W015 打包自取（M2）。
  final bool enableTakeaway;

  /// F-W013 呼叫服务（M2）。
  final bool enableCallService;

  /// `API_MOCK=true` 显式启用内置 mock（演示/验收模式，不访问真实后端）。
  final bool forceMock;

  bool get enableMock => forceMock;
}

/// 全局配置 Provider（测试可用 override 注入固定值）。
final appConfigProvider = Provider<AppConfig>((ref) => AppConfig.fromEnvironment);

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/config/app_config.dart';
import 'order_models.dart';
import 'order_repository.dart';

/// 订单状态轮询器（ADR-0002，F-W009）：
/// - 间隔 5s（AppConfig 可配 5–10s）；启动即拉取一次；
/// - `pause()` 切后台暂停；`resume()` 回前台立即刷新一次并恢复；
/// - 终态（completed/cancelled）自动停止；
/// - 单次失败静默重试下一周期；连续 ≥3 次失败进入手动模式（停止自动轮询），
///   手动刷新成功后自动恢复；
/// - `dispose` 停止一切定时器（离开页面即停，防止多页重复轮询）。
class OrderPoller extends ChangeNotifier {
  OrderPoller({
    required Future<Order> Function(String orderId) fetcher,
    required Duration interval,
  })  : _fetcher = fetcher,
        _interval = interval;

  final Future<Order> Function(String orderId) _fetcher;
  final Duration _interval;

  Timer? _timer;
  int _failures = 0;
  bool _manualMode = false;
  bool _disposed = false;

  /// 最近一次成功拉取的订单（失败时保留旧值供展示）。
  Order? order;
  Object? lastError;

  /// 连续失败 ≥3 次 → 停止自动轮询，展示手动刷新入口（F-W009 / F-W012）。
  bool get manualMode => _manualMode;

  /// 终态后轮询停止。
  bool get stopped =>
      _timer == null && (order?.status.isTerminal ?? false);

  void start(String orderId) {
    _scheduleFetch(orderId);
    _startTimer(orderId);
  }

  void _startTimer(String orderId) {
    _timer?.cancel();
    _timer = Timer.periodic(_interval, (_) => _scheduleFetch(orderId));
  }

  /// 页面不可见（切后台 / 锁屏）暂停轮询。
  void pause() {
    _timer?.cancel();
    _timer = null;
  }

  /// 回前台：立即刷新一次并恢复轮询。
  void resume(String orderId) {
    if (_disposed || _manualMode) return;
    final terminal = order?.status.isTerminal ?? false;
    if (terminal) return;
    _scheduleFetch(orderId);
    _startTimer(orderId);
  }

  /// 手动刷新（连续失败后的用户触发入口）。
  Future<void> manualRefresh(String orderId) => _fetch(orderId);

  void _scheduleFetch(String orderId) {
    scheduleMicrotask(() => _fetch(orderId));
  }

  Future<void> _fetch(String orderId) async {
    if (_disposed) return;
    try {
      final result = await _fetcher(orderId);
      if (_disposed) return;
      order = result;
      lastError = null;
      if (_failures >= 3) {
        // 手动刷新成功 → 恢复自动轮询。
        _manualMode = false;
        if (!result.status.isTerminal) _startTimer(orderId);
      }
      _failures = 0;
      if (result.status.isTerminal) {
        _timer?.cancel();
        _timer = null;
      }
      notifyListeners();
    } catch (e) {
      if (_disposed) return;
      lastError = e;
      _failures++;
      if (_failures >= 3) {
        _timer?.cancel();
        _timer = null;
        _manualMode = true;
      }
      // 轮询失败静默处理（不中断、不弹 toast），保留旧状态供展示。
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    _timer = null;
    super.dispose();
  }
}

/// 轮询器 Provider（autoDispose：离开状态页即销毁并停止轮询）。
final orderPollerProvider = Provider.autoDispose.family<OrderPoller, String>((ref, orderId) {
  final config = ref.watch(appConfigProvider);
  final repo = ref.watch(orderRepositoryProvider);
  final poller = OrderPoller(
    fetcher: repo.getOrder,
    interval: config.pollInterval,
  );
  poller.start(orderId);
  ref.onDispose(poller.dispose);
  return poller;
});

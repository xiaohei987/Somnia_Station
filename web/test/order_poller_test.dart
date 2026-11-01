import 'package:fake_async/fake_async.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:somnia_station_web/features/order/order_models.dart';
import 'package:somnia_station_web/features/order/order_poller.dart';

Order _order(OrderStatus status) => Order(
      orderId: 'o1',
      status: status,
      diningType: DiningType.dineIn,
      totalFen: 1000,
      items: const [],
      createdAt: DateTime(2026, 11, 1),
      rejectReason: null,
      tableName: '3号桌',
      pickupNo: null,
    );

void main() {
  test('终态（completed）后轮询停止（ADR-0002）', () {
    fakeAsync((async) {
      var calls = 0;
      final poller = OrderPoller(
        fetcher: (_) async {
          calls++;
          return _order(OrderStatus.completed);
        },
        interval: const Duration(seconds: 5),
      );
      poller.start('o1');
      async.elapse(const Duration(milliseconds: 1));
      expect(poller.order!.status, OrderStatus.completed);

      final callsAtTerminal = calls;
      async.elapse(const Duration(seconds: 30));
      expect(calls, callsAtTerminal); // 不再轮询
    });
  });

  test('连续失败 ≥3 次进入手动模式并停止自动轮询；手动刷新成功后恢复', () {
    fakeAsync((async) {
      var calls = 0;
      final poller = OrderPoller(
        fetcher: (_) async {
          calls++;
          if (calls <= 3) throw Exception('network');
          return _order(OrderStatus.cooking);
        },
        interval: const Duration(seconds: 5),
      );
      poller.start('o1');
      async.elapse(const Duration(seconds: 1)); // 失败 1
      async.elapse(const Duration(seconds: 5)); // 失败 2
      async.elapse(const Duration(seconds: 5)); // 失败 3 → 手动模式
      expect(poller.manualMode, isTrue);

      final callsInManual = calls;
      async.elapse(const Duration(seconds: 30));
      expect(calls, callsInManual); // 自动轮询已停止

      // 手动刷新成功 → 恢复自动轮询。
      poller.manualRefresh('o1');
      async.elapse(const Duration(milliseconds: 1));
      expect(poller.manualMode, isFalse);
      expect(poller.order!.status, OrderStatus.cooking);

      final resumedCalls = calls;
      async.elapse(const Duration(seconds: 5));
      expect(calls, greaterThan(resumedCalls)); // 轮询恢复
    });
  });

  test('失败期间保留旧状态；单次失败不进入手动模式（F-W009 静默重试）', () {
    fakeAsync((async) {
      var calls = 0;
      final poller = OrderPoller(
        fetcher: (_) async {
          calls++;
          if (calls == 2) throw Exception('network');
          return _order(OrderStatus.pendingAccept);
        },
        interval: const Duration(seconds: 5),
      );
      poller.start('o1');
      async.elapse(const Duration(milliseconds: 1));
      expect(poller.order!.status, OrderStatus.pendingAccept);

      async.elapse(const Duration(seconds: 5)); // 失败 1 → 保留旧值、不手动模式
      expect(poller.order!.status, OrderStatus.pendingAccept);
      expect(poller.manualMode, isFalse);

      async.elapse(const Duration(seconds: 5)); // 恢复成功
      expect(poller.lastError, isNull);
    });
  });

  test('暂停 / 恢复：切后台暂停，回前台立即刷新一次并恢复（ADR-0002）', () {
    fakeAsync((async) {
      var calls = 0;
      final poller = OrderPoller(
        fetcher: (_) async {
          calls++;
          return _order(OrderStatus.cooking);
        },
        interval: const Duration(seconds: 5),
      );
      poller.start('o1');
      async.elapse(const Duration(milliseconds: 1));
      expect(calls, 1);

      poller.pause();
      final pausedCalls = calls;
      async.elapse(const Duration(seconds: 15));
      expect(calls, pausedCalls); // 暂停期间不轮询

      poller.resume('o1');
      async.elapse(const Duration(milliseconds: 1));
      expect(calls, pausedCalls + 1); // 立即刷新一次
      async.elapse(const Duration(seconds: 5));
      expect(calls, greaterThan(pausedCalls + 1)); // 轮询恢复
    });
  });
}

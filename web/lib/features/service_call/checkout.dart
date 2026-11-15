import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:dio/dio.dart';

import '../../core/network/api_client.dart';
import '../../core/network/session_manager.dart';

/// 结账状态（订单页合计栏「结账」按钮，2026-11-02 需求）。
class CheckoutState {
  const CheckoutState({required this.notifying, required this.notified});

  final bool notifying;
  final bool notified;

  bool get idle => !notifying && !notified;
}

/// 结账控制器：通过呼叫服务接口（kind = bill）通知商家前来结账。
/// 通知成功后本会话内标记已通知（按钮禁用）；刷新页面可重新呼叫。
class CheckoutController extends FamilyNotifier<CheckoutState, String> {
  @override
  CheckoutState build(String tableCode) =>
      const CheckoutState(notifying: false, notified: false);

  Future<void> request() async {
    if (state.notifying || state.notified) return;
    state = CheckoutState(notifying: true, notified: false);
    try {
      // 先确保会话（订单页可能未经过点餐流程建立会话）。
      await ref.read(sessionManagerProvider).ensure(arg);
      await ref.read(apiClientProvider).post<dynamic>(
        '/api/v1/service-calls',
        data: {'kind': 'bill'},
        options: Options(extra: {'tableCode': arg}),
      );
      state = const CheckoutState(notifying: false, notified: true);
    } catch (_) {
      // 失败回到可点状态（UI toast 提示原因，可重试）。
      state = const CheckoutState(notifying: false, notified: false);
      rethrow;
    }
  }
}

final checkoutProvider =
    NotifierProvider.family<CheckoutController, CheckoutState, String>(
  CheckoutController.new,
);

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/session_manager.dart';
import 'session_models.dart';

/// 会话状态控制器（F-W001）：进入 `/t/{tableCode}` 后建立 / 恢复会话。
/// 错误（404x 桌台码无效 / 1003 桌台已停用 / 网络失败）由页面级错误态处理。
class SessionController extends FamilyAsyncNotifier<TableSession, String> {
  @override
  Future<TableSession> build(String tableCode) {
    return ref.watch(sessionManagerProvider).ensure(tableCode);
  }
}

final sessionProvider =
    AsyncNotifierProvider.family<SessionController, TableSession, String>(
  SessionController.new,
);

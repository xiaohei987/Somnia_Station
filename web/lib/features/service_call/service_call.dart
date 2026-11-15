import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:dio/dio.dart';

import '../../core/network/api_client.dart';

/// 呼叫服务状态（F-W013）。
class ServiceCallState {
  const ServiceCallState({required this.cooldownUntil});

  final DateTime? cooldownUntil;

  bool get cooling =>
      cooldownUntil != null && DateTime.now().isBefore(cooldownUntil!);
}

/// 呼叫服务控制器：调用后按服务端下发的 `cooldownSeconds` 进入冷却
/// （前端倒计时 + 服务端校验双重防重，F-W013）。
class ServiceCallController extends FamilyNotifier<ServiceCallState, String> {
  @override
  ServiceCallState build(String tableCode) => const ServiceCallState(cooldownUntil: null);

  /// 呼叫成功返回冷却秒数；失败抛出原始异常（UI 提示原因，可重试）。
  Future<int> call() async {
    final res = await ref.read(apiClientProvider).post<dynamic>(
      '/api/v1/service-calls', data: {'kind': 'service'}, options: Options(extra: {'tableCode': arg}),
    );
    final data = (res.data as Map).cast<String, dynamic>();
    final seconds = (data['cooldownSeconds'] as num? ?? 60).toInt();
    state = ServiceCallState(
      cooldownUntil: DateTime.now().add(Duration(seconds: seconds)),
    );
    return seconds;
  }
}

final serviceCallProvider = NotifierProvider.family<ServiceCallController, ServiceCallState, String>(
  ServiceCallController.new,
);

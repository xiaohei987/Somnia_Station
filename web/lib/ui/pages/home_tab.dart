import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

/// 子页「回主页」请求序号：子页每发起一次回主页 +1，主壳监听它切回「主页」页签。
///
/// 底栏切页签不改 URL，顾客从「订单」页签进入子页后点「再点一些」，回到主壳时
/// `?tab=0` 与进壳时相同，主壳不会重置页签（001 的 BUG-03 复发，004 BUG-05）；
/// 所以子页回主页时显式发一次请求。
final homeTabRequestProvider = StateProvider<int>((ref) => 0);

/// 子页「再点一些 / 主页」：请主壳切回主页点单页签，再回到主壳路由。
/// 主壳不在页面栈里（直接输入子页地址）时，由 `?tab=0` 落到主页页签。
void goHome(BuildContext context, String tableCode) {
  ProviderScope.containerOf(context)
      .read(homeTabRequestProvider.notifier)
      .state++;
  context.go('/t/$tableCode?tab=0');
}

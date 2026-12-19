import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../core/theme/tokens.dart';
import 'pages/app_shell.dart';
import 'pages/dish_detail_page.dart';
import 'pages/order_confirm_page.dart';
import 'pages/order_status_page.dart';

/// 路由（ADR-0003 D1）：桌台码深链 `/t/{tableCode}` 直达该桌点单（三 Tab 主壳）；
/// `/` 为无桌台主页（扫门店码 / 直接访问）。详情 / 确认 / 订单状态为全屏子页。
///
/// 2026-11-02 美化：子页统一淡入 + 轻微上移动画（此前无转场，硬切生硬）；
/// 深链路径不变（ADR-0003）。系统开启「减弱动画」时 CustomTransitionPage
/// 仍会执行——幅度极小（4% 位移）且 Hero 不受影响，可接受。
final routerProvider = Provider<GoRouter>((ref) {
  return GoRouter(
    initialLocation: '/',
    routes: [
      GoRoute(
        path: '/',
        builder: (_, __) => const AppShell(),
      ),
      GoRoute(
        path: '/t/:tableCode',
        builder: (_, state) => AppShell(
          tableCode: state.pathParameters['tableCode'],
          // `?tab=` 指定落点页签（BUG-03：子页「再点一些」回主页 Tab）。
          initialTab: int.tryParse(state.uri.queryParameters['tab'] ?? '') ?? 0,
        ),
        routes: [
          GoRoute(
            path: 'dish/:dishId',
            pageBuilder: (_, state) => _fadeSlidePage(
              state: state,
              child: DishDetailPage(
                tableCode: state.pathParameters['tableCode']!,
                dishId: state.pathParameters['dishId']!,
              ),
            ),
          ),
          GoRoute(
            path: 'confirm',
            pageBuilder: (_, state) => _fadeSlidePage(
              state: state,
              child: OrderConfirmPage(
                tableCode: state.pathParameters['tableCode']!,
              ),
            ),
          ),
          GoRoute(
            path: 'order/:orderId',
            pageBuilder: (_, state) => _fadeSlidePage(
              state: state,
              child: OrderStatusPage(
                tableCode: state.pathParameters['tableCode']!,
                orderId: state.pathParameters['orderId']!,
              ),
            ),
          ),
        ],
      ),
    ],
  );
});

/// 子页统一转场：淡入 + 4% 上移（220ms easeOutCubic，AppMotion.base）。
CustomTransitionPage<void> _fadeSlidePage({
  required GoRouterState state,
  required Widget child,
}) {
  return CustomTransitionPage<void>(
    key: state.pageKey,
    child: child,
    transitionDuration: AppMotion.base,
    reverseTransitionDuration: AppMotion.base,
    transitionsBuilder: (_, animation, __, child) {
      final curved =
          CurvedAnimation(parent: animation, curve: Curves.easeOutCubic);
      return FadeTransition(
        opacity: curved,
        child: SlideTransition(
          position: Tween(
            begin: const Offset(0, 0.04),
            end: Offset.zero,
          ).animate(curved),
          child: child,
        ),
      );
    },
  );
}

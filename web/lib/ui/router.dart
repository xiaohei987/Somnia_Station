import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'pages/app_shell.dart';
import 'pages/dish_detail_page.dart';
import 'pages/order_confirm_page.dart';
import 'pages/order_status_page.dart';

/// 路由（ADR-0003 D1）：桌台码深链 `/t/{tableCode}` 直达该桌点单（三 Tab 主壳）；
/// `/` 为无桌台主页（扫门店码 / 直接访问）。详情 / 确认 / 订单状态为全屏子页。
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
        builder: (_, state) =>
            AppShell(tableCode: state.pathParameters['tableCode']),
        routes: [
          GoRoute(
            path: 'dish/:dishId',
            builder: (_, state) => DishDetailPage(
              tableCode: state.pathParameters['tableCode']!,
              dishId: state.pathParameters['dishId']!,
            ),
          ),
          GoRoute(
            path: 'confirm',
            builder: (_, state) => OrderConfirmPage(
              tableCode: state.pathParameters['tableCode']!,
            ),
          ),
          GoRoute(
            path: 'order/:orderId',
            builder: (_, state) => OrderStatusPage(
              tableCode: state.pathParameters['tableCode']!,
              orderId: state.pathParameters['orderId']!,
            ),
          ),
        ],
      ),
    ],
  );
});

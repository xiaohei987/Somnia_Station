import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'pages/dish_detail_page.dart';
import 'pages/menu_page.dart';
import 'pages/order_confirm_page.dart';
import 'pages/order_status_page.dart';
import 'pages/scan_guide_page.dart';

/// 路由（ADR-0003 D1）：桌台码深链 `/t/{tableCode}` 直达点餐页；
/// 子路由均挂在其下，刷新 / 分享链接可达。
final routerProvider = Provider<GoRouter>((ref) {
  return GoRouter(
    initialLocation: '/',
    routes: [
      GoRoute(
        path: '/',
        builder: (_, __) => const ScanGuidePage(),
      ),
      GoRoute(
        path: '/t/:tableCode',
        builder: (_, state) => MenuPage(tableCode: state.pathParameters['tableCode']!),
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

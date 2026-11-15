/* Somnia Station · Service Worker
 * 目的：门店弱网/断网时商家工作台页面壳仍能打开（接口请求不缓存，保证订单数据不脏）。
 * 范围：仅商家工作台（ADR-0004 D5/D6）——顾客端 Flutter 构建不启用 SW，
 * /t/* 及其资产请求一律直连网络，避免缓存陈旧顾客页。
 */
const CACHE = 'somnia-v55';
const SHELL = [
  '/m/',
  '/static/merchant/app.js?v=54',
  '/static/merchant/style.css?v=37',
  '/static/pwa.js?v=30',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
  '/static/merchant.webmanifest'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  const url = new URL(request.url);

  if (request.method !== 'GET') { return; }
  // 接口：只走网络，绝不缓存（订单/菜单必须实时）
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/uploads/')) { return; }
  // 顾客端（Flutter 构建）与根级产物：不缓存（ADR-0004 D6），刷新依赖在线
  if (url.pathname === '/' || url.pathname.startsWith('/t/') || url.pathname.startsWith('/assets/')
      || url.pathname.startsWith('/canvaskit/') || url.pathname.startsWith('/images/')
      || url.pathname.startsWith('/icons/') || url.pathname === '/main.dart.js'
      || url.pathname === '/flutter_bootstrap.js' || url.pathname === '/flutter.js'
      || url.pathname === '/version.json' || url.pathname === '/manifest.json'
      || url.pathname === '/favicon.png' || url.pathname === '/index.html') { return; }

  // 页面导航：网络优先，断网回退缓存壳
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match(request).then((hit) => hit || caches.match('/m/'))
      )
    );
    return;
  }

  // 商家工作台脚本优先使用服务器版本，离线时才回退缓存。
  if (url.pathname === '/static/merchant/app.js') {
    event.respondWith(fetch(request).then((response) => {
      if (response && response.ok && url.origin === location.origin) {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => {});
      }
      return response;
    }).catch(() => caches.match(request)));
    return;
  }

  // 静态资源：stale-while-revalidate
  event.respondWith(
    caches.match(request).then((hit) => {
      const network = fetch(request).then((response) => {
        if (response && response.status === 200 && url.origin === location.origin) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => {});
        }
        return response;
      }).catch(() => hit);
      return hit || network;
    })
  );
});

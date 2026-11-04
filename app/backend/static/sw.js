/* Somnia Station · Service Worker
 * 目的：门店弱网/断网时页面壳仍能打开（接口请求不缓存，保证订单数据不脏）。
 */
const CACHE = 'somnia-v5';
const SHELL = [
  '/m/',
  '/static/merchant/app.js',
  '/static/merchant/style.css',
  '/static/customer/app.js',
  '/static/customer/style.css',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
  '/static/merchant.webmanifest'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL).catch(() => null)).then(() => self.skipWaiting())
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

  // 页面导航：网络优先，断网回退缓存壳
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match(request).then((hit) => hit || caches.match('/m/'))
      )
    );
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

/* Somnia Station · 商家工作台（手机浏览器 / 电脑浏览器通用）
 * 覆盖 PRD 商家端：US-M001 登录、US-M002 新单提醒、US-M003 订单流转、
 * US-M004 菜品管理、US-M005 桌台与二维码、US-M006 门店设置、US-M007 统计
 */
(function () {
  'use strict';

  var API = '/api/v1';
  var TOKEN_KEY = 'somnia:merchant:token';
  var SESSION_KEY = 'somnia:merchant:session';
  var refreshPromise = null;
  var loggingOut = false;
  var loginAttempt = 0;
  var $app = document.getElementById('app');
  var $mask = document.getElementById('mask');
  var $toast = document.getElementById('toast');

  var ORDER_TABS = [
    { key: 'pending_all', label: '待处理' },
    { key: 'pending_accept', label: '待接单' },
    { key: 'cooking', label: '制作中' },
    { key: 'completed', label: '已完成' },
    { key: 'cancelled', label: '已取消' }
  ];

  var REJECT_REASONS = ['菜品售罄', '门店打烊', '暂停接单', '顾客要求取消', '其他'];

  /* F-M009：统一线条矢量图标（stroke 跟随 currentColor），替代导航与空状态中的结构性 emoji。
   * 仅装饰用途：调用处配合 aria-hidden="true"，图标按钮另有 aria-label。 */
  function icon(paths) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + paths + '</svg>';
  }
  var ICONS = {
    orders: icon('<path d="M7 3h10a1 1 0 0 1 1 1v16l-3-2-3 2-3-2-3 2V4a1 1 0 0 1 1-1Z"/>' +
      '<path d="M9 8h6M9 12h6"/>'),
    dishes: icon('<path d="M4 11h16a8 8 0 0 1-16 0Z"/><path d="M12 11V7"/><path d="M9 4c0-1 1.5-1.5 3-1.5S15 3 15 4"/>'),
    tables: icon('<path d="M4 10h16"/><path d="M6 10v9M18 10v9"/><path d="M9 10V6a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v4"/>'),
    calls: icon('<path d="M13 4a5 5 0 0 0-5 5v3l-2 4h14l-2-4V9a5 5 0 0 0-5-5Z"/><path d="M10.6 20a2 2 0 0 0 2.8 0"/>'),
    stats: icon('<path d="M5 20V10M12 20V4M19 20v-6"/>'),
    settings: icon('<path d="M4 8h9M17 8h3"/><circle cx="15" cy="8" r="2"/><path d="M4 16h3M11 16h9"/><circle cx="9" cy="16" r="2"/>'),
    inbox: icon('<path d="M4 13l2-7h12l2 7v6H4v-6Z"/><path d="M4 13h5l1 2h4l1-2h5"/>'),
    lock: icon('<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'),
    close: icon('<path d="M6 6l12 12M18 6L6 18"/>')
  };

  function emptyIcon(custom) {
    return '<div class="ic">' + (custom || ICONS.inbox) + '</div>';
  }

  var state = {
    token: null,
    user: null,
    store: null,
    storeSaving: false,
    view: 'orders',
    orderTab: 'pending_all',
    orders: [],
    orderPage: 1,
    orderTotal: 0,
    orderLoaded: false,
    orderError: "",
    orderLoading: false,
    orderRequest: 0,
    orderBusy: {},
    counts: {},
    dishes: [],
    categories: [],
    dishKeyword: '',
    dishCategory: '',
    dishBusy: {},
    tables: [],
    tableBusy: {},
    calls: [],
    callTab: 'pending',
    callIds: null,
    callError: '',
    callActionError: '',
    callLoaded: false,
    callLoading: false,
    callRequest: 0,
    callBusy: {},
    summary: null,
    topToday: [],
    topWeek: [],
    revenue: null,
    statsLoading: false,
    statsError: '',
    statsFrom: '',
    statsTo: '',
    statsRequest: 0,
    cursor: 0,
    pendingIds: null,
    polling: false,
    pollTimer: null,
    muted: false,
    lastOrderKey: ''
  };

  /* ---------------- 工具 ---------------- */
  function money(cents) { return ((cents || 0) / 100).toFixed(2); }

  function esc(text) {
    return String(text == null ? '' : text)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  var toastTimer = null;
  function toast(message) {
    $toast.textContent = message;
    $toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { $toast.classList.remove('show'); }, 2200);
  }

  function timeText(value) {
    if (!value) { return ''; }
    var date = new Date(value);
    if (isNaN(date.getTime())) { return value; }
    var pad = function (n) { return (n < 10 ? '0' : '') + n; };
    var now = new Date();
    var sameDay = date.toDateString() === now.toDateString();
    return (sameDay ? '' : (date.getMonth() + 1) + '/' + date.getDate() + ' ') +
      pad(date.getHours()) + ':' + pad(date.getMinutes());
  }

  function savedSession() {
    try {
      var value = JSON.parse(localStorage.getItem(SESSION_KEY) || 'null');
      if (value && !value.clientId) { value.clientId = randomId(); localStorage.setItem(SESSION_KEY, JSON.stringify(value)); }
      return value;
    } catch (e) { return null; }
  }
  function terminalSessionError(error) {
    return ['session_invalid', 'session_expired', 'session_revoked', 'refresh_invalid', 'account_disabled'].indexOf(error.reason) !== -1;
  }
  function randomId() {
    var bytes = new Uint8Array(16); crypto.getRandomValues(bytes);
    return Array.prototype.map.call(bytes, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function sameSession(a, b) {
    return !!a && !!b && (a.clientId && b.clientId ? a.clientId === b.clientId : a.refreshToken === b.refreshToken);
  }
  function saveSession(data, expected) {
    if (expected && (!sameSession(savedSession(), expected) || savedSession().refreshToken !== expected.refreshToken)) {
      throw new Error('登录状态已更改，请重试');
    }
    var previous = !expected && savedSession();
    if (previous) { journal('delete', previous).catch(function () {}); }
    var session = { accessToken: data.accessToken, refreshToken: data.refreshToken,
      clientId: expected && expected.clientId || randomId(),
      expiresAt: Date.now() + data.expiresIn * 1000,
      refreshAt: Date.now() + Math.max(0, data.expiresIn * 1000 - Math.min(60000, data.expiresIn * 100)) };
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    localStorage.setItem(TOKEN_KEY, session.accessToken);
    state.token = session.accessToken;
  }
  // IndexedDB commits before the request, unlike WebView's batched localStorage
  // writes. Keep the last completed record so a process kill cannot lose the
  // only copy of a rotated credential before localStorage reaches disk.
  function journal(operation, value) {
    return new Promise(function (resolve, reject) {
      var request = indexedDB.open('somnia-auth-state', 1);
      request.onupgradeneeded = function () { request.result.createObjectStore('records'); };
      request.onerror = function () { reject(new Error('无法保存续期状态，请重试')); };
      request.onsuccess = function () {
        var database = request.result;
        var tx = database.transaction('records', operation === 'get' ? 'readonly' : 'readwrite');
        var store = tx.objectStore('records');
        var item = operation === 'put' ? store.put(value, 'refresh') : store.get('refresh');
        var result;
        item.onsuccess = function () {
          result = item.result;
          if (operation === 'delete' && result && result.clientId === value.clientId) { store.delete('refresh'); }
        };
        tx.oncomplete = function () { database.close(); resolve(result); };
        tx.onerror = tx.onabort = function () { database.close(); reject(new Error('无法保存续期状态，请重试')); };
      };
    });
  }
  function recoverJournal() {
    return withAuthLock(function () { return journal('get').then(function (record) {
      var session = savedSession();
      if (!record) { return; }
      if (!session || record.clientId !== session.clientId) { return journal('delete', record); }
      if (record.refreshToken !== session.refreshToken) { return; }
      if (record.result) {
        var recovered = Object.assign({}, record.result);
        recovered.expiresIn = Math.max(0, recovered.expiresIn - Math.floor((Date.now() - record.receivedAt) / 1000));
        saveSession(recovered, session);
      }
      else { session.pendingId = record.requestId; localStorage.setItem(SESSION_KEY, JSON.stringify(session)); }
    }); });
  }
  function rawApi(path, options) {
    var headers = {};
    if (options.body !== undefined) { headers['Content-Type'] = 'application/json'; }
    var token = options.token || state.token;
    if (token && path.indexOf('/auth/merchant/login') !== 0 && path.indexOf('/auth/merchant/refresh') !== 0) { headers.Authorization = 'Bearer ' + token; }
    var controller = new AbortController();
    var timeout = setTimeout(function () { controller.abort(); }, 15000);
    return fetch(API + path, { method: options.method || 'GET', headers: headers, signal: controller.signal,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined, cache: 'no-store' })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (payload && payload.code === 0) { return payload.data; }
        var error = new Error((payload && payload.message) || '请求失败');
        error.code = payload && payload.code; error.reason = payload && payload.data && payload.data.reason;
        throw error;
      }).finally(function () { clearTimeout(timeout); });
  }
  function databaseLock(task) {
    return new Promise(function (resolve, reject) {
      var request = indexedDB.open('somnia-auth-lock', 1);
      request.onupgradeneeded = function () { request.result.createObjectStore('locks'); };
      request.onerror = function () { reject(new Error('无法协调登录续期，请重试')); };
      request.onsuccess = function () {
        var database = request.result, owner = Math.random().toString(36).slice(2) + Date.now();
        function acquire() {
          var tx = database.transaction('locks', 'readwrite'), store = tx.objectStore('locks'), got = false;
          var get = store.get('refresh');
          get.onsuccess = function () {
            if (!get.result || get.result.until < Date.now()) {
              store.put({ owner: owner, until: Date.now() + 120000 }, 'refresh'); got = true;
            }
          };
          tx.onerror = function () { database.close(); reject(new Error('无法协调登录续期，请重试')); };
          tx.oncomplete = function () {
            if (!got) { setTimeout(acquire, 250); return; }
            Promise.resolve().then(task).then(function (value) { release(); resolve(value); }, function (error) { release(); reject(error); });
          };
        }
        function release() {
          var tx = database.transaction('locks', 'readwrite'), store = tx.objectStore('locks');
          var get = store.get('refresh');
          get.onsuccess = function () { if (get.result && get.result.owner === owner) { store.delete('refresh'); } };
          tx.oncomplete = function () { database.close(); };
        }
        acquire();
      };
    });
  }
  function withAuthLock(task) {
    return navigator.locks && navigator.locks.request
      ? navigator.locks.request('somnia-merchant-refresh', task) : databaseLock(task);
  }
  function refreshSession(force) {
    if (refreshPromise) { return refreshPromise; }
    var initial = savedSession();
    if (!initial) { return Promise.reject(new Error('旧版登录已过期，请重新登录')); }
    function run() {
      var latest = savedSession();
      if (!latest) { throw new Error('登录状态已移除'); }
      if (!sameSession(latest, initial)) { throw new Error('登录状态已更改，请重试'); }
      if (latest.refreshToken !== initial.refreshToken || (!force && (latest.refreshAt || latest.expiresAt - 60000) > Date.now())) {
        state.token = latest.accessToken; return;
      }
      var pending = latest.pendingId;
      if (!pending) {
        pending = randomId();
        latest.pendingId = pending; localStorage.setItem(SESSION_KEY, JSON.stringify(latest));
      }
      var record = { clientId: latest.clientId, refreshToken: latest.refreshToken, requestId: pending };
      return journal('put', record).then(function () {
        if (!sameSession(savedSession(), latest)) {
          return journal('delete', record).then(function () { throw new Error('登录状态已更改'); });
        }
        return rawApi('/auth/merchant/refresh', { method: 'POST', body: { refreshToken: latest.refreshToken, requestId: pending } });
      }).then(function (data) {
        if (!sameSession(savedSession(), latest)) {
          return journal('delete', record).then(function () { throw new Error('登录状态已更改'); });
        }
        record.result = data;
        record.receivedAt = Date.now();
        return journal('put', record).then(function () { saveSession(data, latest); });
      }).catch(function (error) {
          if (!sameSession(savedSession(), latest)) { journal('delete', record).catch(function () {}); }
          if (!loggingOut && terminalSessionError(error) && sameSession(savedSession(), latest)) { clearLogin('登录已失效，请重新登录'); }
          throw error;
        });
    }
    refreshPromise = withAuthLock(run).finally(function () { refreshPromise = null; });
    return refreshPromise;
  }
  function api(path, options) {
    options = options || {};
    var auth = path.indexOf('/auth/merchant/login') === 0 || path.indexOf('/auth/merchant/refresh') === 0;
    var session = savedSession();
    if (session) { state.token = session.accessToken; }
    var ready = !auth && session && (session.refreshAt || session.expiresAt - 60000) <= Date.now() ? refreshSession(false) : Promise.resolve();
    var requestToken;
    return ready.then(function () { requestToken = state.token; return rawApi(path, options); }).catch(function (error) {
      if (!auth && error.reason === 'access_expired' && !savedSession()) {
        if (state.token && state.token === requestToken) { clearLogin('旧版登录已过期，请重新登录'); }
        throw error;
      }
      if (!auth && error.reason === 'access_expired' && savedSession()) {
        var current = savedSession();
        if (requestToken && current.accessToken !== requestToken) {
          state.token = current.accessToken;
          if ((options.method || 'GET').toUpperCase() === 'GET') { return rawApi(path, options); }
          throw new Error('登录已续期，请确认操作结果后重试');
        }
        return refreshSession(true).then(function () {
          if ((options.method || 'GET').toUpperCase() === 'GET') { return rawApi(path, options); }
          throw new Error('登录已续期，请确认操作结果后重试');
        });
      }
      if (!auth && !loggingOut && terminalSessionError(error) && state.token && state.token === requestToken && (!savedSession() || savedSession().accessToken === requestToken)) { clearLogin('登录已失效，请重新登录'); }
      throw error;
    });
  }

  /* ---------------- 提醒音 ---------------- */
  var audioCtx = null;
  function beep() {
    if (state.muted) { return; }
    try {
      if (!audioCtx) { audioCtx = new (window.AudioContext || window.webkitAudioContext)(); }
      [880, 1180].forEach(function (freq, index) {
        var osc = audioCtx.createOscillator();
        var gain = audioCtx.createGain();
        osc.type = 'sine';
        osc.frequency.value = freq;
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        var start = audioCtx.currentTime + index * 0.16;
        gain.gain.setValueAtTime(0.0001, start);
        gain.gain.exponentialRampToValueAtTime(0.25, start + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.14);
        osc.start(start);
        osc.stop(start + 0.16);
      });
    } catch (e) {}
  }

  function notifyNewOrder(count) {
    beep();
    try { if (!state.muted && navigator.vibrate) { navigator.vibrate([60, 80, 60]); } } catch (e) {}
    toast('有 ' + count + ' 个新订单，请及时接单');
  }

  function notifyServiceCalls(count) {
    beep();
    try { if (!state.muted && navigator.vibrate) { navigator.vibrate([60, 80, 60]); } } catch (e) {}
    toast('有 ' + count + ' 个新服务呼叫，请及时处理');
  }

  /* ---------------- 登录 ---------------- */
  function renderLogin(message) {
    stopPolling();
    $app.innerHTML = '' +
      '<div class="login">' +
        '<h2>商家工作台</h2>' +
        '<p>Somnia Station · 堂食扫码点餐<br>更换访问地址或端口、清除浏览器数据后需要重新登录。</p>' +
        (message ? '<div class="card form-error" role="alert">' + esc(message) + '</div>' : '') +
        '<div class="field"><label>账号</label><input id="username" autocomplete="username" placeholder="manager"></div>' +
        '<div class="field"><label>密码</label><input id="password" type="password" autocomplete="current-password" placeholder="密码"></div>' +
        '<button class="btn-block" id="doLogin">登录</button>' +
        '<p class="muted" style="margin-top:20px;text-align:center">演示账号：manager / manager123（店长）· staff / staff123（店员）</p>' +
      '</div>';
    document.getElementById('doLogin').onclick = doLogin;
    document.getElementById('password').addEventListener('keydown', function (event) {
      if (event.key === 'Enter') { doLogin(); }
    });
  }

  function doLogin() {
    var username = (document.getElementById('username').value || '').trim();
    var password = document.getElementById('password').value || '';
    if (!username || !password) { toast('请输入账号和密码'); return; }
    loginAttempt++;
    api('/auth/merchant/login', { method: 'POST', body: { username: username, password: password } })
      .then(function (data) {
        saveSession(data);
        state.user = data.user;
        boot();
      })
      .catch(function (error) { toast(error.message); });
  }

  function clearBusinessState() {
    state.store = null; state.orders = []; state.orderLoaded = false; state.orderPage = 1;
    state.orderTotal = 0; state.orderError = ''; state.orderRequest++;
    state.counts = {}; state.dishes = []; state.categories = []; state.tables = [];
    state.calls = []; state.callIds = null; state.callLoaded = false; state.callError = ''; state.callActionError = ''; state.callRequest++;
    state.summary = null; state.topToday = []; state.topWeek = []; state.revenue = null;
    state.statsFrom = ''; state.statsTo = ''; state.statsError = ''; state.statsLoading = false; state.statsRequest++;
  }

  function clearLogin(message) {
    var previous = savedSession();
    state.token = null; state.user = null; state.cursor = 0; state.pendingIds = null;
    clearBusinessState();
    try { localStorage.removeItem(TOKEN_KEY); localStorage.removeItem(SESSION_KEY); } catch (e) {}
    if (previous) { journal('delete', previous).catch(function () {}); }
    stopPolling(); renderLogin(message || '');
  }
  function logout() {
    var exiting = savedSession();
    if (loggingOut) { return; }
    loggingOut = true;
    var oldToken = state.token, attempt = loginAttempt;
    clearLogin('已退出本机，正在确认服务端会话状态');
    var request = exiting
      ? rawApi('/auth/merchant/logout-session', { method: 'POST', body: { refreshToken: exiting.refreshToken, requestId: exiting.pendingId || '' } })
      : rawApi('/auth/merchant/logout', { method: 'POST', token: oldToken });
    request.then(function (data) {
      if (!savedSession() && !state.token && attempt === loginAttempt) { renderLogin(data.serverRevoked ? '已退出，当前设备会话已撤销' : '已退出本机；无法确认服务端会话是否撤销'); }
    }).catch(function () {
      if (!savedSession() && !state.token && attempt === loginAttempt) { renderLogin('已退出本机；无法确认服务端会话是否撤销'); }
    }).finally(function () { loggingOut = false; });
  }

  window.addEventListener('storage', function (event) {
    if (event.key === SESSION_KEY && event.oldValue && !event.newValue && state.token) {
      try { journal('delete', JSON.parse(event.oldValue)).catch(function () {}); } catch (e) {}
      state.token = null; state.user = null; state.cursor = 0; state.pendingIds = null;
      clearBusinessState();
      stopPolling(); renderLogin('本机登录已退出');
    }
  });

  /* ---------------- 外壳 ---------------- */
  function tabsFor() {
    var tabs = [
      { key: 'orders', label: '订单', ic: ICONS.orders },
      { key: 'dishes', label: '菜品', ic: ICONS.dishes },
      { key: 'tables', label: '桌台', ic: ICONS.tables },
      { key: 'calls', label: '呼叫', ic: ICONS.calls }
    ];
    if (state.user && state.user.role === 'manager') {
      tabs.push({ key: 'stats', label: '统计', ic: ICONS.stats });
      tabs.push({ key: 'settings', label: '设置', ic: ICONS.settings });
    }
    return tabs;
  }

  function shell(content) {
    var tabs = tabsFor();
    var pending = (state.counts.pending_accept || 0);
    var html = '' +
      '<header class="topbar"><div class="topbar-inner">' +
        '<div class="meta"><h1>' + esc(state.store ? state.store.name : '门店') + '</h1>' +
        '<div class="sub">' + esc(state.user ? state.user.displayName : '') + ' · ' +
        (state.user && state.user.role === 'manager' ? '店长' : '店员') + '</div></div>' +
        '<button class="pill ' + (pending ? 'alert' : '') + '" id="pendingPill">待接单 ' + pending + '</button>' +
        '<button class="pill" id="logoutBtn">退出</button>' +
      '</div></header>' + content +
      '<nav class="tabbar" aria-label="主导航"><div class="tabbar-inner">' + tabs.map(function (tab) {
        var callsPending = state.callIds ? Object.keys(state.callIds).length : 0;
        var badge = tab.key === 'orders' ? '<b class="dot" data-order-badge' + (pending ? '' : ' hidden') + '>' + pending + '</b>' :
          tab.key === 'calls' ? '<b class="dot" data-call-badge' + (callsPending ? '' : ' hidden') + '>' + callsPending + '</b>' : '';
        return '<button data-view="' + tab.key + '" aria-current="' + (state.view === tab.key ? 'page' : 'false') + '" class="' + (state.view === tab.key ? 'active' : '') + '">' +
          badge + '<span class="ic">' + tab.ic + '</span><span>' + tab.label + '</span></button>';
      }).join('') + '</div></nav>';
    $app.innerHTML = html;

    document.getElementById('logoutBtn').onclick = function () { logout(); };
    document.getElementById('pendingPill').onclick = function () {
      state.view = 'orders'; state.orderTab = 'pending_accept'; state.orders = []; state.orderPage = 1; state.orderLoaded = false; reloadOrders();
    };
    Array.prototype.forEach.call($app.querySelectorAll('.tabbar button'), function (button) {
      button.onclick = function () {
        state.view = button.getAttribute('data-view');
        render();
        loadView();
      };
    });
  }

  function render() {
    if (state.view === 'orders') { renderOrders(); }
    else if (state.view === 'dishes') { renderDishes(); }
    else if (state.view === 'tables') { renderTables(); }
    else if (state.view === 'calls') { renderCalls(); }
    else if (state.view === 'stats') { renderStats(); }
    else if (state.view === 'settings') { renderSettings(); }
  }

  /* ---------------- 订单 ---------------- */
  function renderOrders() {
    var counts = state.counts || {};
    var segHtml = ORDER_TABS.map(function (tab) {
      var count = tab.key === 'pending_all' ? (counts.pendingTotal || 0) : (counts[tab.key] || 0);
      return '<button data-tab="' + tab.key + '" aria-pressed="' + (state.orderTab === tab.key) + '" class="' + (state.orderTab === tab.key ? 'active' : '') + '">' +
        tab.label + (count ? ' ' + count : '') + '</button>';
    }).join('');
    var body = state.orders.map(orderCard).join('');
    if (!state.orderLoaded && state.orderLoading) { body = '<div class="empty" role="status">正在加载订单…</div>'; }
    else if (!state.orders.length && !state.orderError) { body = '<div class="empty">' + emptyIcon() + '<p>暂无订单</p></div>'; }
    if (state.orderError) { body = '<div class="card" role="alert">' + esc(state.orderError) + ' <button class="chip" id="retryOrders">重试</button></div>' + body; }
    if (state.orderLoaded && state.orders.length < state.orderTotal) {
      body += '<button class="btn-line" id="moreOrders"' + (state.orderLoading ? ' disabled' : '') + '>' + (state.orderLoading ? '加载中…' : '加载更多') + '</button>';
    }
    shell('<div class="page" aria-busy="' + state.orderLoading + '"><div class="seg" id="orderSeg">' + segHtml + '</div>' +
      '<button class="chip order-refresh" id="refreshOrders"' + (state.orderLoading ? ' disabled' : '') + '>刷新订单</button>' + body + '</div>');
    document.getElementById('orderSeg').addEventListener('click', function (event) {
      var button = event.target.closest('button[data-tab]');
      if (!button || state.orderTab === button.getAttribute('data-tab')) { return; }
      state.orderTab = button.getAttribute('data-tab');
      state.orders = []; state.orderPage = 1; state.orderTotal = 0; state.orderLoaded = false; state.orderError = '';
      refreshOrders().then(renderCurrentOrders).catch(function () { renderCurrentOrders(); });
      renderOrders();
    });
    document.getElementById('refreshOrders').onclick = function () { reloadOrders(); };
    var retry = document.getElementById('retryOrders');
    if (retry) { retry.onclick = function () { reloadOrders(); }; }
    var more = document.getElementById('moreOrders');
    if (more) { more.onclick = function () {
      refreshOrders(true).then(renderCurrentOrders).catch(renderCurrentOrders);
      renderOrders();
    }; }
    bindOrderActions();
  }

  function renderCurrentOrders() { if (state.view === 'orders') { renderOrders(); } }
  function reloadOrders() {
    refreshOrders().then(renderCurrentOrders).catch(renderCurrentOrders);
    renderCurrentOrders();
  }

  function statusTag(status) {
    var text = { pending_pay: '待支付', pending_accept: '待接单', cooking: '制作中', completed: '已完成', cancelled: '已取消' };
    return '<span class="tag ' + status + '">' + (text[status] || status) + '</span>';
  }

  function orderCard(order) {
    var items = (order.items || []).map(function (item) {
      return '<div class="row"><span>' + esc(item.name + (item.specs && item.specs.length ? '（' + item.specs.join(' / ') + '）' : '')) + ' × ' + item.quantity + '</span><b>¥' + money(item.subtotal) + '</b></div>';
    }).join('');
    var note = order.note ? '<div class="note">备注：' + esc(order.note) + '</div>' : '';
    var reject = order.rejectReason ? '<div class="note">拒单原因：' + esc(order.rejectReason) + '</div>' : '';
    var ops = '';
    var disabled = state.orderBusy[order.orderId] ? ' disabled' : '';
    if (order.status === 'pending_pay') {
      ops = '<button class="primary" data-act="pay" data-id="' + esc(order.orderId) + '"' + disabled + '>确认收款</button>' +
        '<button class="danger" data-act="reject" data-id="' + esc(order.orderId) + '"' + disabled + '>拒单</button>';
    } else if (order.status === 'pending_accept') {
      ops = '<button class="primary" data-act="accept" data-id="' + esc(order.orderId) + '"' + disabled + '>接单</button>' +
        '<button class="danger" data-act="reject" data-id="' + esc(order.orderId) + '"' + disabled + '>拒单</button>';
    } else if (order.status === 'cooking') {
      ops = '<button class="dark" data-act="complete" data-id="' + esc(order.orderId) + '"' + disabled + '>出餐完成</button>';
    }
    return '' +
      '<div class="card ' + (order.status === 'pending_accept' || order.status === 'pending_pay' ? 'urgent' : '') + '">' +
        '<div class="card-head">' +
          '<span class="table">' + esc(order.diningType === 'takeaway' ? '打包自取 · ' + order.pickupNo : (order.table ? order.table.name : '—')) + '</span>' +
          statusTag(order.status) +
          '<span class="when">' + timeText(order.createdAt) + '</span>' +
        '</div>' +
        '<div class="items">' + items + '</div>' +
        note + reject +
        '<button class="chip order-details" data-order-details="' + esc(order.orderId) + '">查看详情</button>' +
        '<div class="amount"><span>' + (order.diningType === 'takeaway' ? '打包自取' : order.diners + ' 人') + ' · 共 ' + order.amount.itemCount + ' 件</span>' +
        '<b>¥' + money(order.amount.total) + '</b></div>' +
        (ops ? '<div class="ops">' + ops + '</div>' : '') +
      '</div>';
  }

  function bindOrderActions() {
    Array.prototype.forEach.call($app.querySelectorAll('[data-order-details]'), function (button) {
      button.onclick = function () { showOrderDetails(button.getAttribute('data-order-details')); };
    });
    Array.prototype.forEach.call($app.querySelectorAll('.ops button[data-act]'), function (button) {
      button.onclick = function () {
        var orderId = button.getAttribute('data-id'), act = button.getAttribute('data-act');
        if (state.orderBusy[orderId]) { return; }
        if (act === 'reject') { openRejectSheet(orderId); return; }
        var question = act === 'complete' ? '确认已出餐完成？' : act === 'pay' ? '确认已收到顾客付款？' : '确认接单？接单后开始制作';
        if (!window.confirm(question)) { return; }
        submitOrderAction(orderId, act === 'pay' ? 'confirm-payment' : act);
      };
    });
  }

  function submitOrderAction(orderId, action, reason) {
    if (state.orderBusy[orderId]) { return; }
    state.orderBusy[orderId] = true;
    renderCurrentOrders();
    var actionSheet = sheetNode;
    var options = { method: 'POST' };
    if (action === 'reject') { options.body = { reason: reason }; }
    return api('/merchant/orders/' + encodeURIComponent(orderId) + '/' + action, options).then(function () {
      if (action === 'reject' && sheetNode === actionSheet) { closeSheet(); }
      toast({ accept: '已接单，开始制作', 'confirm-payment': '已确认收款，等待接单', complete: '订单已完成', reject: '已拒单' }[action]);
    }).catch(function (error) {
      if (error.code === 1006) { toast('订单状态已变化，正在刷新'); return; }
      if (error.name === 'AbortError' || error instanceof TypeError || !error.code) {
        return api('/merchant/orders/' + encodeURIComponent(orderId)).then(function (order) {
          toast('操作结果待确认，订单当前状态：' + ({ pending_pay: '待支付', pending_accept: '待接单', cooking: '制作中', completed: '已完成', cancelled: '已取消' }[order.status] || order.status));
        }).catch(function () { toast('操作结果未知，请联网刷新订单后确认'); });
      }
      toast(error.message);
    }).finally(function () {
      delete state.orderBusy[orderId];
      if (sheetNode && sheetNode === actionSheet) { var submit = sheetNode.querySelector('#confirmReject'); if (submit) { submit.disabled = false; } }
      reloadOrders(); refreshCounts().catch(function () {});
    });
  }

  function showOrderDetails(orderId) {
    var sheet = openSheet('<h3>订单详情</h3><p role="status">正在加载…</p><button class="btn-line" data-close>关闭</button>');
    sheet.querySelector('[data-close]').onclick = closeSheet;
    api('/merchant/orders/' + encodeURIComponent(orderId)).then(function (order) {
      if (sheet !== sheetNode) { return; }
      var items = (order.items || []).map(function (item) {
        return '<div class="row"><span>' + esc(item.name + (item.specs && item.specs.length ? '（' + item.specs.join(' / ') + '）' : '')) + ' × ' + item.quantity + '（¥' + money(item.price) + '）' +
          (item.note ? '<br>备注：' + esc(item.note) : '') + '</span><b>¥' + money(item.subtotal) + '</b></div>';
      }).join('');
      sheet.innerHTML = '<h3>订单详情</h3><p>订单号：' + esc(order.no) + '<br>' + (order.diningType === 'takeaway' ? '打包自取 · 取餐号：' + esc(order.pickupNo) : '桌台：' + esc(order.table ? order.table.name : '—')) +
        '<br>状态：' + statusTag(order.status) + '<br>下单时间：' + esc(order.createdAt) + (order.diningType === 'takeaway' ? '' : '<br>人数：' + order.diners) + '</p>' +
        '<div class="items">' + items + '</div><p>整单备注：' + esc(order.note || '无') + '</p><p>合计：¥' + money(order.amount.total) + '</p>' +
        '<button class="btn-line" data-close>关闭</button>';
      sheet.querySelector('[data-close]').onclick = closeSheet;
    }).catch(function (error) {
      if (sheet !== sheetNode) { return; }
      sheet.innerHTML = '<h3>订单详情</h3><p role="alert">' + esc(error.message) + '</p><button class="btn-line" data-close>关闭</button>';
      sheet.querySelector('[data-close]').onclick = closeSheet;
    });
  }

  function openRejectSheet(orderId) {
    var html = '<h3>拒单原因</h3>' +
      '<div class="seg" style="flex-wrap:wrap;overflow:visible">' +
      REJECT_REASONS.map(function (reason, index) {
        return '<button data-reason="' + esc(reason) + '" class="' + (index === 0 ? 'active' : '') + '">' + esc(reason) + '</button>';
      }).join('') + '</div>' +
      '<div class="field"><label for="rejectOther">原因（最多 100 字）</label><input id="rejectOther" maxlength="100" placeholder="填写其他原因"></div>' +
      '<button class="btn-block danger-block" id="confirmReject">确认拒单</button>' +
      '<button class="btn-line" data-close>取消</button>';
    var sheet = openSheet(html), chosen = REJECT_REASONS[0];
    sheet.querySelector('[data-close]').onclick = closeSheet;
    sheet.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-reason]');
      if (!button) { return; }
      chosen = button.getAttribute('data-reason');
      Array.prototype.forEach.call(sheet.querySelectorAll('button[data-reason]'), function (item) { item.classList.toggle('active', item === button); });
    });
    sheet.querySelector('#confirmReject').onclick = function () {
      var other = (sheet.querySelector('#rejectOther').value || '').trim();
      if (chosen === '其他' && !other) { toast('请填写拒单原因'); return; }
      var reason = other || chosen;
      if (!reason || reason.length > 100 || state.orderBusy[orderId]) { return; }
      this.disabled = true;
      submitOrderAction(orderId, 'reject', reason);
    };
  }

  /* ---------------- 菜品 ---------------- */
  function renderDishes() {
    var grouped = {};
    var visible = state.dishes.filter(function (dish) {
      return (!state.dishCategory || dish.categoryId === state.dishCategory) &&
        (!state.dishKeyword || dish.name.toLowerCase().indexOf(state.dishKeyword.toLowerCase()) !== -1);
    });
    visible.forEach(function (dish) { (grouped[dish.categoryId] = grouped[dish.categoryId] || []).push(dish); });
    var html = '<div class="page">' +
      '<div class="seg"><button class="active" style="flex:1;text-align:center">共 ' + visible.length + ' 道菜</button>' +
      '<button id="addDishBtn" style="flex:1;text-align:center">+ 新增菜品</button>' +
      (state.user && state.user.role === 'manager' ? '<button id="manageCategories">分类管理</button>' : '') + '</div>' +
      '<div class="card"><div class="field"><label for="dishSearch">搜索菜品</label><input id="dishSearch" value="' + esc(state.dishKeyword) + '"></div>' +
      '<div class="field"><label for="dishFilter">分类</label><select id="dishFilter"><option value="">全部分类</option>' +
      state.categories.map(function (category) { return '<option value="' + esc(category.id) + '"' + (state.dishCategory === category.id ? ' selected' : '') + '>' + esc(category.name) + '</option>'; }).join('') +
      '</select></div><button class="btn-line" id="applyDishFilter">搜索</button></div>';
    if (!visible.length) { html += '<div class="empty">' + emptyIcon() + '<p>没有匹配的菜品</p></div>'; }
    var displayedCategories = state.categories.slice();
    Object.keys(grouped).forEach(function (id) {
      if (!state.categories.some(function (category) { return category.id === id; })) { displayedCategories.push({ id: id, name: '已删除分类' }); }
    });
    displayedCategories.forEach(function (category) {
      var dishes = grouped[category.id] || [];
      if (!dishes.length) { return; }
      html += '<div class="card"><div style="font-weight:700;font-size:14px;margin-bottom:6px">' + esc(category.name) +
        ' <span class="muted">' + dishes.length + '</span></div>';
      dishes.forEach(function (dish) {
        html += '<div class="dish-row" data-dish="' + dish.id + '">' +
          '<div class="info"><div class="n">' + esc(dish.name) + '</div>' +
          '<div class="p">¥' + money(dish.price) + ' · 月销 ' + (dish.monthlySales || 0) + '</div></div>' +
          '<div class="btns">' +
            '<button class="chip ' + (dish.status === 'on' ? 'on' : '') + '" data-set="on" data-id="' + dish.id + '">上架</button>' +
            '<button class="chip ' + (dish.status === 'soldout' ? 'soldout' : '') + '" data-set="soldout" data-id="' + dish.id + '">售罄</button>' +
            '<button class="chip ' + (dish.status === 'off' ? 'off' : '') + '" data-set="off" data-id="' + dish.id + '">下架</button>' +
          '</div></div>';
      });
      html += '</div>';
    });
    html += '</div>';
    shell(html);

    Array.prototype.forEach.call($app.querySelectorAll('button[data-set]'), function (button) {
      button.onclick = function () {
        var dishId = button.getAttribute('data-id');
        var status = button.getAttribute('data-set');
        if (state.dishBusy[dishId]) { return; }
        state.dishBusy[dishId] = true;
        Array.prototype.forEach.call($app.querySelectorAll('button[data-set]'), function (item) { if (item.getAttribute('data-id') === dishId) { item.disabled = true; } });
        api('/merchant/dishes/' + dishId + '/status', { method: 'PATCH', body: { status: status } })
          .then(function () { toast('已更新'); })
          .catch(function (error) { toast(error.code ? error.message : '操作结果未知，请刷新后确认'); })
          .finally(function () { delete state.dishBusy[dishId]; loadDishes().catch(function () { toast('菜品刷新失败，请重试'); }); });
      };
    });
    document.getElementById('addDishBtn').onclick = function () { openDishForm(); };
    var manage = document.getElementById('manageCategories');
    if (manage) { manage.onclick = openCategoryManager; }
    document.getElementById('applyDishFilter').onclick = function () {
      state.dishKeyword = document.getElementById('dishSearch').value.trim();
      state.dishCategory = document.getElementById('dishFilter').value;
      renderDishes();
    };
    Array.prototype.forEach.call($app.querySelectorAll('.dish-row .info'), function (node) {
      node.onclick = function () {
        var id = node.parentNode.getAttribute('data-dish');
        var dish = state.dishes.filter(function (item) { return item.id === id; })[0];
        if (dish) { openDishForm(dish); }
      };
    });
  }

  function openCategoryManager() {
    if (!state.user || state.user.role !== 'manager') { return; }
    var html = '<h3>分类管理</h3><p>排序数字越小越靠前。</p>' +
      state.categories.map(function (category) {
        return '<div class="card category-edit" data-category-id="' + esc(category.id) + '">' +
          '<div class="field"><label>分类名称<input class="category-name" maxlength="30" value="' + esc(category.name) + '"></label></div>' +
          '<div class="field"><label>排序<input class="category-sort" type="number" min="0" max="999" step="1" value="' + category.sort + '"></label></div>' +
          '<p class="muted">' + (category.dishCount || 0) + ' 道菜</p><div class="ops">' +
          '<button class="ghost" data-category-action="save">保存</button><button class="danger" data-category-action="delete">删除</button></div></div>';
      }).join('') +
      '<div class="card category-edit" data-category-id=""><h4>新增分类</h4>' +
      '<div class="field"><label>分类名称<input class="category-name" maxlength="30"></label></div>' +
      '<div class="field"><label>排序<input class="category-sort" type="number" min="0" max="999" step="1" value="0"></label></div>' +
      '<button class="btn-block" data-category-action="save">新增分类</button></div>' +
      '<button class="btn-line" data-category-close>关闭</button>';
    var sheet = openSheet(html), saving = false;
    sheet.querySelector('[data-category-close]').onclick = closeSheet;
    sheet.onclick = function (event) {
      var button = event.target.closest('[data-category-action]');
      if (!button || saving) { return; }
      var row = button.closest('[data-category-id]'), id = row.getAttribute('data-category-id');
      var action = button.getAttribute('data-category-action');
      var name = row.querySelector('.category-name').value.trim(), sortText = row.querySelector('.category-sort').value;
      var sort = Number(sortText);
      if (action === 'delete') {
        if (!window.confirm('删除分类后，其下菜品将全部下架。确认删除「' + name + '」？')) { return; }
      } else if (!name || name.length > 30 || !sortText || !Number.isInteger(sort) || sort < 0 || sort > 999) {
        toast('分类名称须为 1 至 30 个字，排序须为 0 至 999 的整数'); return;
      }
      saving = true; button.disabled = true;
      var options = { method: action === 'delete' ? 'DELETE' : id ? 'PUT' : 'POST' };
      if (action !== 'delete') { options.body = { name: name, sort: sort }; }
      api('/merchant/categories' + (id ? '/' + encodeURIComponent(id) : ''), options)
        .then(function () {
          toast(action === 'delete' ? '分类已删除，菜品已下架' : '分类已保存');
          return loadDishes().then(function () { if (sheet === sheetNode) { openCategoryManager(); } });
        }).catch(function (error) { toast(error.code ? error.message : '操作结果未知，请刷新后确认'); })
        .finally(function () { saving = false; button.disabled = false; });
    };
  }

  function mountSpecEditor(sheet, dish) {
    var original = JSON.parse(JSON.stringify((dish && dish.specs) || []));
    var groups = JSON.parse(JSON.stringify(original));
    var oldSkus = (dish && dish.skus) || [];
    var availability = {};
    var skuByKey = {};
    function key(ids) { return ids.slice().sort().join('|'); }
    function newId(prefix) { return prefix + Date.now().toString(36) + Math.random().toString(36).slice(2, 12); }
    oldSkus.forEach(function (sku) { skuByKey[key(sku.optionIds)] = sku.skuId; });

    function combinations() {
      var result = [{ ids: [], names: [] }];
      groups.forEach(function (group) {
        var choices = group.options.slice();
        if (!group.required) { choices.unshift(null); }
        var next = [];
        result.forEach(function (partial) {
          choices.forEach(function (option) {
            if (next.length < 201) {
              next.push({ ids: partial.ids.concat(option ? [option.id] : []),
                names: partial.names.concat(option ? [option.name || '未命名'] : []) });
            }
          });
        });
        result = next;
      });
      return groups.length ? result : [];
    }
    combinations().forEach(function (combo) { availability[key(combo.ids)] = !!skuByKey[key(combo.ids)]; });

    var host = sheet.querySelector('#specEditor');
    function draw() {
      var html = groups.map(function (group, gi) {
        return '<fieldset class="spec-group"><legend>规格组 ' + (gi + 1) + '</legend>' +
          '<label>规格组名称<input data-spec="group-name" data-g="' + gi + '" value="' + esc(group.name) + '" maxlength="60"></label>' +
          '<label class="spec-check"><input type="checkbox" data-spec="required" data-g="' + gi + '"' + (group.required ? ' checked' : '') + '> 必选</label>' +
          group.options.map(function (option, oi) {
            return '<div class="spec-option"><label>选项名称<input data-spec="option-name" data-g="' + gi + '" data-o="' + oi + '" value="' + esc(option.name) + '" maxlength="60"></label>' +
              '<label>差价（元）<input type="number" step="0.01" data-spec="option-price" data-g="' + gi + '" data-o="' + oi + '" value="' + (option.priceDelta == null ? '' : (option.priceDelta / 100).toFixed(2)) + '"></label>' +
              '<button type="button" class="chip" data-spec-action="remove-option" data-g="' + gi + '" data-o="' + oi + '">删除选项</button></div>';
          }).join('') +
          '<button type="button" class="chip" data-spec-action="add-option" data-g="' + gi + '">+ 选项</button> ' +
          '<button type="button" class="chip" data-spec-action="remove-group" data-g="' + gi + '">删除规格组</button></fieldset>';
      }).join('');
      var combos = combinations();
      html += '<button type="button" class="chip" data-spec-action="add-group">+ 添加规格组</button>';
      if (combos.length > 200) {
        html += '<p role="alert">规格组合超过 200 种，请减少选项。</p>';
      } else if (combos.length) {
        html += '<p>可售组合（取消勾选表示不可售）</p>' + combos.map(function (combo, i) {
          var k = key(combo.ids);
          return '<label class="spec-check"><input type="checkbox" data-spec="available" data-combo="' + i + '"' + (availability[k] === false ? '' : ' checked') + '> <span data-combo-label="' + i + '">' + esc(combo.names.join(' / ') || '不选规格') + '</span></label>';
        }).join('');
      }
      host.innerHTML = html;
    }
    host.oninput = function (event) {
      var el = event.target, type = el.getAttribute('data-spec');
      var gi = Number(el.getAttribute('data-g')), oi = Number(el.getAttribute('data-o'));
      if (type === 'group-name') { groups[gi].name = el.value.trim(); }
      if (type === 'option-name') { groups[gi].options[oi].name = el.value.trim(); }
      if (type === 'option-price') {
        var value = el.value.trim();
        groups[gi].options[oi].priceDelta = /^-?\d+(\.\d{1,2})?$/.test(value) ? Math.round(Number(value) * 100) : null;
      }
      if (type === 'option-name') {
        combinations().forEach(function (combo, i) {
          var label = host.querySelector('[data-combo-label="' + i + '"]');
          if (label) label.textContent = combo.names.join(' / ') || '不选规格';
        });
      }
    };
    host.onchange = function (event) {
      var el = event.target, type = el.getAttribute('data-spec');
      if (type === 'available') { availability[key(combinations()[Number(el.getAttribute('data-combo'))].ids)] = el.checked; }
      if (type === 'required') { groups[Number(el.getAttribute('data-g'))].required = el.checked; draw(); }
    };
    host.onclick = function (event) {
      var el = event.target.closest('[data-spec-action]');
      if (!el) return;
      var gi = Number(el.getAttribute('data-g')), oi = Number(el.getAttribute('data-o'));
      switch (el.getAttribute('data-spec-action')) {
        case 'add-group': groups.push({ groupId: newId('g'), name: '', required: true, options: [{ id: newId('p'), name: '', priceDelta: 0 }] }); break;
        case 'remove-group': groups.splice(gi, 1); break;
        case 'add-option': groups[gi].options.push({ id: newId('p'), name: '', priceDelta: 0 }); break;
        case 'remove-option': groups[gi].options.splice(oi, 1); break;
      }
      draw();
    };
    draw();
    return function (price) {
      if (groups.some(function (g) { return !g.name || !g.options.length || g.options.some(function (o) { return !o.name || o.priceDelta === null; }); })) {
        throw new Error('请填写每个规格组、选项名称和有效差价');
      }
      var combos = combinations();
      if (combos.length > 200) throw new Error('规格组合超过 200 种，请减少选项');
      var unchanged = JSON.stringify(groups) === JSON.stringify(original) && (!dish || dish.price === price);
      return { specs: groups, skus: combos.filter(function (c) { return availability[key(c.ids)] !== false; }).map(function (c) {
        return { skuId: unchanged && skuByKey[key(c.ids)] ? skuByKey[key(c.ids)] : newId('sku'), optionIds: c.ids };
      }) };
    };
  }

  function openDishForm(dish) {
    var editing = !!dish;
    var categoryOptions = state.categories.map(function (category) {
      var selected = editing && dish.categoryId === category.id ? ' selected' : '';
      return '<option value="' + category.id + '"' + selected + '>' + esc(category.name) + '</option>';
    }).join('');
    var html = '<h3>' + (editing ? '编辑菜品' : '新增菜品') + '</h3>' +
      '<div class="field"><label>名称 *</label><input id="dishName" maxlength="60" value="' + esc(editing ? dish.name : '') + '"></div>' +
      '<div class="field"><label>价格（元）*</label><input id="dishPrice" type="number" step="0.01" min="0" value="' +
        (editing ? (dish.price / 100).toFixed(2) : '') + '"></div>' +
      '<div class="field"><label>分类 *</label><select id="dishCategory">' + categoryOptions + '</select></div>' +
      '<div class="field"><label>描述</label><textarea id="dishDesc" maxlength="500">' + esc(editing ? dish.description : '') + '</textarea></div>' +
      '<section class="field" aria-label="菜品规格"><h4>菜品规格（可选）</h4><div id="specEditor"></div></section>' +
      '<div class="field"><label>图片（可选，JPEG/PNG/WebP/GIF）</label><input id="dishImage" type="file" accept="image/jpeg,image/png,image/webp,image/gif"></div>' +
      (editing && dish.image ? '<div class="muted" style="margin-bottom:10px">当前图片：' + esc(dish.image) + '</div>' : '') +
      '<button class="btn-block" id="saveDish">保存</button>' +
      (editing && state.user && state.user.role === 'manager' ? '<button class="btn-line danger-text" id="deleteDish" style="margin-top:8px">删除菜品</button>' : '');
    var sheet = openSheet(html);
    var imageUrl = editing ? dish.image : '';
    var collectSpecs = mountSpecEditor(sheet, dish);
    var uploading = false, uploadGeneration = 0, saving = false;

    sheet.querySelector('#dishImage').onchange = function (event) {
      var file = event.target.files && event.target.files[0];
      if (!file) { return; }
      var generation = ++uploadGeneration;
      uploading = false;
      if (file.size > 5 * 1024 * 1024) { toast('图片不要超过 5MB'); return; }
      if (['image/jpeg', 'image/png', 'image/webp', 'image/gif'].indexOf(file.type) < 0) { toast('请选择 JPEG、PNG、WebP 或 GIF 图片'); return; }
      uploading = true;
      toast('上传中…');
      api('/auth/merchant/me').then(function () {
        return fetch(API + '/merchant/uploads?filename=' + encodeURIComponent(file.name), {
          method: 'POST',
          headers: { Authorization: 'Bearer ' + state.token, 'Content-Type': file.type || 'image/jpeg' },
          body: file
        });
      }).then(function (response) { return response.json(); })
        .then(function (payload) {
          if (generation !== uploadGeneration || sheet !== sheetNode) { return; }
          if (payload.code === 0) { imageUrl = payload.data.url; toast('图片已上传'); }
          else { toast(payload.message); }
        }).catch(function () { if (generation === uploadGeneration) { toast('上传失败，请重试'); } })
        .finally(function () { if (generation === uploadGeneration) { uploading = false; } });
    };

    sheet.querySelector('#saveDish').onclick = function () {
      var name = (sheet.querySelector('#dishName').value || '').trim();
      var priceText = sheet.querySelector('#dishPrice').value.trim();
      var categoryId = sheet.querySelector('#dishCategory').value;
      var description = sheet.querySelector('#dishDesc').value || '';
      if (saving) { return; }
      if (uploading) { toast('图片上传中，请稍候'); return; }
      if (!name || name.length > 60) { toast('菜品名称须为 1 至 60 个字'); return; }
      if (!categoryId) { toast('请选择分类'); return; }
      if (description.length > 500) { toast('描述不能超过 500 个字'); return; }
      if (!/^\d+(\.\d{1,2})?$/.test(priceText)) { toast('请输入非负价格，最多两位小数'); return; }
      var parts = priceText.split('.');
      var cents = Number(parts[0]) * 100 + Number(((parts[1] || '') + '00').slice(0, 2));
      if (!Number.isSafeInteger(cents) || cents > 10000000) { toast('价格不能超过 100000 元'); return; }
      var body = {
        name: name,
        price: cents,
        categoryId: categoryId,
        description: description,
        image: imageUrl || ''
      };
      try {
        var config = collectSpecs(body.price);
        body.specs = config.specs;
        body.skus = config.skus;
      } catch (error) { toast(error.message); return; }
      saving = true; this.disabled = true;
      var saveButton = this;
      var request = editing
        ? api('/merchant/dishes/' + dish.id, { method: 'PUT', body: body })
        : api('/merchant/dishes', { method: 'POST', body: body });
      request.then(function () {
        if (sheet === sheetNode) { closeSheet(); }
        toast('已保存');
        return loadDishes();
      }).catch(function (error) { toast(error.code ? error.message : '保存结果未知，请刷新后确认'); })
        .finally(function () { saving = false; saveButton.disabled = false; });
    };

    var del = sheet.querySelector('#deleteDish');
    if (del) {
      del.onclick = function () {
        if (saving || uploading) { return; }
        if (!window.confirm('删除菜品后不可恢复，确认？')) { return; }
        saving = true; del.disabled = true;
        api('/merchant/dishes/' + dish.id, { method: 'DELETE' })
          .then(function () { closeSheet(); toast('已删除'); loadDishes(); })
          .catch(function (error) { toast(error.code ? error.message : '删除结果未知，请刷新后确认'); })
          .finally(function () { saving = false; del.disabled = false; });
      };
    }
  }

  /* ---------------- 桌台 ---------------- */
  function renderTables() {
    var isManager = state.user && state.user.role === 'manager';
    var html = '<div class="page"><div class="seg">' +
      '<button class="active" style="flex:1;text-align:center">共 ' + state.tables.length + ' 张桌</button>' +
      (isManager
        ? '<button id="addTableBtn" style="flex:1;text-align:center">+ 新增桌台</button>' : '') +
      '</div><div class="table-grid">';
    state.tables.forEach(function (table) {
      var id = esc(table.id);
      var disabled = state.tableBusy[table.id] ? ' disabled' : '';
      html += '<div class="table-card"><div class="n">' + esc(table.name) + '</div>' +
        '<div class="st ' + esc(table.status) + '">' + (table.status === 'dining' ? '就餐中' : '空闲') +
        ' · ' + (table.enabled ? '已启用' : '已停用') + '<br>未完结 ' + (table.openOrderCount || 0) + ' 单</div>' +
        '<div class="acts">' + (isManager ? '<button class="qr" data-qr="' + id + '">二维码</button>' : '') +
        '<button data-release="' + id + '"' + disabled + '>释放</button></div>' +
        (isManager ? '<div class="acts"><button data-edit-table="' + id + '">编辑</button></div>' : '') + '</div>';
    });
    html += '</div><p class="muted" style="margin-top:12px">点「二维码」可查看并保存桌台码；顾客扫码即进入点餐页。</p></div>';
    shell(html);

    Array.prototype.forEach.call($app.querySelectorAll('button[data-qr]'), function (button) {
      button.onclick = function () { openQrSheet(button.getAttribute('data-qr')); };
    });
    Array.prototype.forEach.call($app.querySelectorAll('button[data-release]'), function (button) {
      button.onclick = function () {
        var id = button.getAttribute('data-release');
        var table = state.tables.filter(function (item) { return item.id === id; })[0];
        if (!table || state.tableBusy[id]) { return; }
        if (!window.confirm('确认释放「' + table.name + '」？当前有 ' + (table.openOrderCount || 0) + ' 个未完结订单。')) { return; }
        state.tableBusy[id] = true;
        button.disabled = true;
        api('/merchant/tables/' + encodeURIComponent(id) + '/release', { method: 'POST' })
          .then(function () { toast('桌台已释放'); })
          .catch(function (error) { toast(error.code ? error.message : '操作结果未知，请刷新桌台确认'); })
          .finally(function () { delete state.tableBusy[id]; loadTables().catch(function () { toast('刷新失败，请重试'); }); });
      };
    });
    Array.prototype.forEach.call($app.querySelectorAll('button[data-edit-table]'), function (button) {
      button.onclick = function () {
        var table = state.tables.filter(function (item) { return item.id === button.getAttribute('data-edit-table'); })[0];
        if (table) { openTableForm(table); }
      };
    });
    var addBtn = document.getElementById('addTableBtn');
    if (addBtn) { addBtn.onclick = function () { openTableForm(); }; }
  }

  function openQrSheet(tableId) {
    api('/merchant/tables/' + tableId + '/qrcode').then(function (data) {
      var html = '<h3>' + esc(data.tableName) + ' · 桌台码</h3>' +
        '<div class="qr-box" id="qrBox">' + data.svg + '</div>' +
        '<p class="muted" style="text-align:center;word-break:break-all" id="qrUrl">' + esc(data.url) + '</p>' +
        '<div class="field" style="margin-top:10px"><label>二维码地址前缀（换成手机能访问的地址，扫码才打得开）</label>' +
        '<input id="qrBase" value="' + esc(data.baseUsed) + '"></div>' +
        '<div class="seg" id="qrBasePick" style="flex-wrap:wrap;overflow:visible"></div>' +
        '<button class="btn-block" id="applyBase">使用此地址显示二维码</button>' +
        '<p class="muted">修改地址不会使旧桌台码失效；更换地址后请重新打印。</p>' +
        '<button class="btn-line" id="regenerateQr">更换桌台码</button>' +
        '<div class="field" style="margin-top:10px"><a class="btn-line" style="display:block;text-align:center;text-decoration:none;line-height:1.4" id="savePng">下载二维码 PNG（可打印 / 存相册）</a></div>' +
        '<div class="field"><button class="btn-line" id="openUrl">在新窗口打开点餐页</button></div>';
      var sheet = openSheet(html);
      var current = { url: data.url, base: data.baseUsed, code: data.tableCode };
      var pngGeneration = 0;
      var pngObjectUrl = null;
      var qrGeneration = 0;

      function refreshPng() {
        var png = sheet.querySelector('#savePng');
        var generation = ++pngGeneration;
        png.removeAttribute('href');
        if (pngObjectUrl) { URL.revokeObjectURL(pngObjectUrl); pngObjectUrl = null; }
        api('/auth/merchant/me').then(function () {
          return fetch(API + '/merchant/tables/' + encodeURIComponent(tableId) + '/qrcode.png?scale=12&base=' + encodeURIComponent(current.base), {headers: {Authorization: 'Bearer ' + state.token}});
        })
          .then(function (response) { if (!response.ok) { throw new Error('下载失败'); } return response.blob(); })
          .then(function (blob) {
            if (sheet === sheetNode && generation === pngGeneration) { pngObjectUrl = URL.createObjectURL(blob); png.href = pngObjectUrl; }
          }).catch(function () { toast('二维码下载暂不可用'); });
        png.setAttribute('download', 'table-' + current.code + '.png');
      }
      refreshPng();

      api('/system/addresses').then(function (info) {
        var pick = sheet.querySelector('#qrBasePick');
        var list = (info.candidates || []).filter(function (item) { return item.indexOf('127.0.0.1') < 0; });
        if (!list.length) { return; }
        pick.innerHTML = list.map(function (item) {
          return '<button data-base="' + esc(item) + '">' + esc(item.replace(/^https?:\/\//, '')) + '</button>';
        }).join('');
        pick.addEventListener('click', function (event) {
          var button = event.target.closest('button[data-base]');
          if (!button) { return; }
          sheet.querySelector('#qrBase').value = button.getAttribute('data-base');
          Array.prototype.forEach.call(pick.querySelectorAll('button'), function (item) {
            item.classList.toggle('active', item === button);
          });
        });
      }).catch(function () {});

      sheet.querySelector('#applyBase').onclick = function () {
        var base = (sheet.querySelector('#qrBase').value || '').trim();
        if (!/^https?:\/\//.test(base)) { toast('地址需以 http:// 或 https:// 开头'); return; }
        var generation = ++qrGeneration;
        api('/merchant/tables/' + tableId + '/qrcode?base=' + encodeURIComponent(base)).then(function (fresh) {
          if (sheet !== sheetNode || generation !== qrGeneration) { return; }
          current.url = fresh.url;
          current.base = fresh.baseUsed;
          current.code = fresh.tableCode;
          sheet.querySelector('#qrBox').innerHTML = fresh.svg;
          sheet.querySelector('#qrUrl').textContent = fresh.url;
          refreshPng();
          toast('二维码已按新地址生成');
        }).catch(function (error) { toast(error.message); });
      };

      sheet.querySelector('#regenerateQr').onclick = function () {
        if (!window.confirm('更换后旧二维码立即失效，已打印的二维码也不能再使用。确认更换？')) { return; }
        var button = this;
        button.disabled = true;
        sheet.querySelector('#applyBase').disabled = true;
        qrGeneration++;
        pngGeneration++;
        if (pngObjectUrl) { URL.revokeObjectURL(pngObjectUrl); pngObjectUrl = null; }
        current.url = '';
        sheet.querySelector('#savePng').removeAttribute('href');
        sheet.querySelector('#qrBox').textContent = '正在更换桌台码…';
        sheet.querySelector('#qrUrl').textContent = '';
        api('/merchant/tables/' + encodeURIComponent(tableId) + '/qrcode/regenerate', { method: 'POST' })
          .then(function () {
            // The old code is already invalid, even if loading the replacement fails.
            current.url = '';
            sheet.querySelector('#savePng').removeAttribute('href');
            sheet.querySelector('#qrBox').textContent = '正在获取新二维码…';
            sheet.querySelector('#qrUrl').textContent = '';
            return api('/merchant/tables/' + encodeURIComponent(tableId) + '/qrcode?base=' + encodeURIComponent(current.base));
          }).then(function (fresh) {
            current.url = fresh.url; current.base = fresh.baseUsed; current.code = fresh.tableCode;
            sheet.querySelector('#qrBox').innerHTML = fresh.svg;
            sheet.querySelector('#qrUrl').textContent = fresh.url;
            refreshPng();
            toast('桌台码已更换，请保存并重新打印');
            return loadTables();
          }).catch(function (error) {
            sheet.querySelector('#qrBox').textContent = '请关闭后重新查看二维码';
            toast((error.message || '操作结果未知') + '，请关闭后重新查看二维码');
          }).finally(function () { button.disabled = false; sheet.querySelector('#applyBase').disabled = false; });
      };

      sheet.querySelector('#openUrl').onclick = function () { if (current.url) { window.open(current.url, '_blank'); } };
    }).catch(function (error) { toast(error.message); });
  }

  function openTableForm(table) {
    var editing = !!table;
    var html = '<h3>' + (editing ? '编辑桌台' : '新增桌台') + '</h3>' +
      '<div class="field"><label for="tableName">桌号 *</label><input id="tableName" maxlength="30" value="' + esc(editing ? table.name : '') + '" placeholder="如 9号桌"></div>' +
      '<div class="field"><label for="tableSeats">座位数</label><input id="tableSeats" type="number" value="' + (editing ? table.seats : 4) + '" min="1" max="50" step="1"></div>' +
      (editing ? '<div class="field"><label><input id="tableEnabled" type="checkbox" style="width:auto"' + (table.enabled ? ' checked' : '') + '> 启用桌台</label></div>' : '') +
      '<button class="btn-block" id="saveTable">保存</button>';
    var sheet = openSheet(html);
    sheet.querySelector('#saveTable').onclick = function () {
      var name = (sheet.querySelector('#tableName').value || '').trim();
      var seatsText = sheet.querySelector('#tableSeats').value;
      var seats = Number(seatsText);
      if (!name || name.length > 30) { toast('桌号须为 1 至 30 个字'); return; }
      if (!seatsText || !Number.isInteger(seats) || seats < 1 || seats > 50) { toast('座位数须为 1 至 50 的整数'); return; }
      var enabled = editing && sheet.querySelector('#tableEnabled').checked;
      if (editing && table.enabled && !enabled && !window.confirm('停用桌台后顾客将不能下单。当前有 ' + (table.openOrderCount || 0) + ' 个未完结订单，确认停用？')) { return; }
      var button = this;
      button.disabled = true;
      var body = { name: name, seats: seats };
      if (editing) { body.enabled = enabled; }
      api('/merchant/tables' + (editing ? '/' + encodeURIComponent(table.id) : ''), {
        method: editing ? 'PUT' : 'POST', body: body
      }).then(function () { if (sheet === sheetNode) { closeSheet(); } toast(editing ? '桌台已保存' : '桌台已创建'); return loadTables(); })
        .catch(function (error) { toast(error.message); })
        .finally(function () { button.disabled = false; });
    };
  }

  /* ---------------- 服务呼叫 ---------------- */
  function renderCalls() {
    var html = '<div class="page"><div class="seg" id="callSeg">' +
      '<button data-call-tab="pending" aria-pressed="' + (state.callTab === 'pending') + '" class="' + (state.callTab === 'pending' ? 'active' : '') + '">未处理</button>' +
      '<button data-call-tab="resolved" aria-pressed="' + (state.callTab === 'resolved') + '" class="' + (state.callTab === 'resolved' ? 'active' : '') + '">已处理</button></div>' +
      '<button class="chip order-refresh" id="refreshCalls"' + (state.callLoading ? ' disabled' : '') + '>刷新呼叫</button>';
    if (state.callError) {
      html += '<div class="card" role="alert">' + esc(state.callError) + (state.callLoaded ? '；下方为上次结果' : '') +
        ' <button class="chip" id="retryCalls">重试</button></div>';
    }
    if (state.callActionError) { html += '<div class="card" role="alert">' + esc(state.callActionError) + '</div>'; }
    if (!state.callLoaded && !state.callError) { html += '<div class="empty" role="status">正在加载呼叫…</div>'; }
    else if (state.callLoaded && !state.calls.length) { html += '<div class="empty">' + emptyIcon(ICONS.calls) + '<p>暂无' + (state.callTab === 'pending' ? '未处理' : '已处理') + '呼叫</p></div>'; }
    var kinds = { service: '呼叫服务', bill: '请求结账', water: '请求加水' };
    state.calls.forEach(function (call) {
      html += '<div class="card"><div class="card-head"><span class="table">' + esc(call.table ? call.table.name : '未知桌台') + '</span>' +
        '<span class="tag">' + (call.status === 'pending' ? '未处理' : '已处理') + '</span>' +
        '<span class="when">' + esc(timeText(call.createdAt)) + '</span></div>' +
        '<div>' + esc(kinds[call.kind] || call.kind) + '</div>' + (call.note ? '<div class="note">备注：' + esc(call.note) + '</div>' : '') +
        (call.status === 'pending' ? '<div class="ops"><button class="primary" data-resolve-call="' + esc(call.id) + '"' + (state.callBusy[call.id] ? ' disabled' : '') + '>标记已处理</button></div>' : '') + '</div>';
    });
    html += '<p class="muted">列表最多显示最近 100 条呼叫。</p></div>';
    shell(html);
    document.getElementById('callSeg').onclick = function (event) {
      var button = event.target.closest('[data-call-tab]');
      if (!button || button.getAttribute('data-call-tab') === state.callTab) { return; }
      state.callTab = button.getAttribute('data-call-tab'); state.calls = []; state.callLoaded = false; state.callError = '';
      loadCalls();
    };
    document.getElementById('refreshCalls').onclick = loadCalls;
    var retry = document.getElementById('retryCalls');
    if (retry) { retry.onclick = loadCalls; }
    Array.prototype.forEach.call($app.querySelectorAll('[data-resolve-call]'), function (button) {
      button.onclick = function () {
        var id = button.getAttribute('data-resolve-call');
        if (state.callBusy[id]) { return; }
        state.callBusy[id] = true; state.callActionError = ''; button.disabled = true;
        api('/merchant/service-calls/' + encodeURIComponent(id) + '/resolve', { method: 'POST' })
          .then(function () { toast('呼叫已处理'); })
          .catch(function (error) { state.callActionError = error.code ? error.message : '操作结果未知，请刷新后确认'; })
          .finally(function () {
            delete state.callBusy[id];
            reconcileCalls().catch(function () {});
            if (state.view === 'calls') { loadCalls(); }
          });
      };
    });
  }

  function loadCalls() {
    var tab = state.callTab, request = ++state.callRequest;
    state.callLoading = true; state.callError = '';
    if (state.view === 'calls') { renderCalls(); }
    return api('/merchant/service-calls?status=' + encodeURIComponent(tab)).then(function (data) {
      if (request !== state.callRequest || tab !== state.callTab) { return; }
      state.calls = data.list || []; state.callLoaded = true;
    }).catch(function (error) {
      if (request === state.callRequest && tab === state.callTab) { state.callError = '呼叫加载失败：' + error.message; }
    }).finally(function () {
      if (request !== state.callRequest) { return; }
      state.callLoading = false;
      if (state.view === 'calls') { renderCalls(); }
    });
  }

  /* ---------------- 统计 ---------------- */
  function renderStats() {
    if (state.user && state.user.role !== 'manager') {
      shell('<div class="empty"><div class="ic">' + ICONS.lock + '</div><p>营业统计仅店长可查看</p></div>');
      return;
    }
    var s = state.summary;
    var html = '<div class="page">';
    if (state.statsError) {
      html += '<div class="card" role="alert">' + esc(state.statsError) + (s ? '；下方为上次查询结果' : '') +
        ' <button class="chip" id="retryStats">重试</button></div>';
    }
    if (!s) {
      if (!state.statsError) { html += '<div class="empty" role="status">正在加载统计…</div>'; }
      shell(html + '</div>');
      var retry = document.getElementById('retryStats');
      if (retry) { retry.onclick = loadStats; }
      return;
    }
    html += '<div class="stat-grid">' +
      '<div class="stat"><div class="label">今日营收</div><div class="value">¥' + money(s.revenue) + '</div></div>' +
      '<div class="stat"><div class="label">今日订单</div><div class="value">' + (s.orderCount || 0) + '<small>单</small></div></div>' +
      '<div class="stat"><div class="label">客单价</div><div class="value">¥' + money(s.avgTicket) + '</div></div>' +
      '<div class="stat"><div class="label">已完成 / 已取消</div><div class="value">' + (s.completedCount || 0) + ' / ' + (s.cancelledCount || 0) + '</div></div>' +
      '</div>';

    html += '<div class="card"><div style="font-weight:700;font-size:14px;margin-bottom:8px">今日菜品 TOP</div>' + bars(state.topToday) + '</div>';
    html += '<div class="card"><div style="font-weight:700;font-size:14px;margin-bottom:8px">近 7 天菜品 TOP</div>' + bars(state.topWeek) + '</div>';

    var series = (state.revenue && state.revenue.series) || [];
    var max = Math.max.apply(null, series.map(function (item) { return item.revenue; }).concat([1]));
    html += '<div class="card"><h3>营收及订单趋势</h3><div class="field"><label for="statsFrom">开始日期</label>' +
      '<input type="date" id="statsFrom" value="' + esc(state.statsFrom) + '"></div>' +
      '<div class="field"><label for="statsTo">结束日期</label><input type="date" id="statsTo" value="' + esc(state.statsTo) + '"></div>' +
      '<button class="btn-line" id="queryStats"' + (state.statsLoading ? ' disabled' : '') + '>' + (state.statsLoading ? '查询中…' : '查询') + '</button>' +
      '<p class="muted">当前结果：' + esc(state.revenue.from) + ' 至 ' + esc(state.revenue.to) + '</p>' +
      (series.length ? series.map(function (item) {
        return '<div class="bar-row"><span class="name">' + item.date.slice(5) + '</span>' +
          '<span class="bar"><i style="width:' + Math.round(item.revenue / max * 100) + '%"></i></span>' +
          '<span>¥' + money(item.revenue) + ' · ' + item.orderCount + ' 单</span></div>';
      }).join('') : '<p class="muted">该日期范围暂无订单</p>') + '</div>';
    html += '<p class="muted">口径：' + esc((s.caliber || '') ) + '；客单价为营收除以计入营收订单数；订单数包含取消单；菜品销量统计未取消订单。日期按门店时区。</p></div>';
    shell(html);
    var retryStats = document.getElementById('retryStats');
    if (retryStats) { retryStats.onclick = loadStats; }
    document.getElementById('queryStats').onclick = function () {
      var from = document.getElementById('statsFrom').value, to = document.getElementById('statsTo').value;
      if (!from || !to || from > to) { toast('请选择有效日期，开始日期不能晚于结束日期'); return; }
      state.statsFrom = from; state.statsTo = to;
      loadStats();
    };
  }

  function bars(list) {
    if (!list || !list.length) { return '<p class="muted">暂无数据</p>'; }
    var max = Math.max.apply(null, list.map(function (item) { return item.quantity; }).concat([1]));
    return list.map(function (item) {
      return '<div class="bar-row"><span class="name">' + esc(item.name) + '</span>' +
        '<span class="bar"><i style="width:' + Math.round(item.quantity / max * 100) + '%"></i></span>' +
        '<span class="num">' + item.quantity + '</span></div>';
    }).join('');
  }

  /* ---------------- 设置 ---------------- */
  function renderSettings() {
    var store = state.store || {};
    var html = '<div class="page">' +
      '<div class="card">' +
        '<div class="field"><label for="storeName">门店名称</label><input id="storeName" maxlength="60" value="' + esc(store.name || '') + '"></div>' +
        '<div class="field"><label for="storeAnnouncement">门店公告</label><textarea id="storeAnnouncement" maxlength="200">' + esc(store.announcement || '') + '</textarea></div>' +
        '<div class="field"><label>营业开始</label><input id="storeOpen" type="time" value="' + esc(store.openTime || '09:00') + '"></div>' +
        '<div class="field"><label>营业结束</label><input id="storeClose" type="time" value="' + esc(store.closeTime || '22:00') + '"></div>' +
        '<div class="field"><label>默认就餐人数</label><input id="storeDiners" type="number" min="1" max="20" value="' + (store.defaultDiners || 1) + '"></div>' +
        '<div class="field"><label>支付模式</label><select id="storePay">' +
          '<option value="offline"' + (store.paymentMode === 'offline' ? ' selected' : '') + '>线下收款（下单即待接单）</option>' +
          '<option value="online"' + (store.paymentMode === 'online' ? ' selected' : '') + '>在线支付（M2，下单进待支付）</option>' +
        '</select></div>' +
        '<button class="btn-block" id="saveStore"' + (state.storeSaving ? ' disabled' : '') + '>' + (state.storeSaving ? '保存中…' : '保存门店设置') + '</button>' +
      '</div>' +
      '<div class="card muted">修改后顾客端下次请求可获取最新设置。</div></div>';
    shell(html);
    document.getElementById('saveStore').onclick = function () {
      if (state.storeSaving) { return; }
      var name = document.getElementById('storeName').value.trim();
      var announcement = document.getElementById('storeAnnouncement').value;
      var open = document.getElementById('storeOpen').value, close = document.getElementById('storeClose').value;
      var dinersText = document.getElementById('storeDiners').value, diners = Number(dinersText);
      if (!name || name.length > 60) { toast('门店名称须为 1 至 60 个字'); return; }
      if (announcement.length > 200) { toast('门店公告不能超过 200 个字'); return; }
      if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(open) || !/^([01]\d|2[0-3]):[0-5]\d$/.test(close)) { toast('请填写有效的营业时间'); return; }
      if (!dinersText || !Number.isInteger(diners) || diners < 1 || diners > 20) { toast('默认人数须为 1 至 20 的整数'); return; }
      var button = this;
      state.storeSaving = true; button.disabled = true; button.textContent = '保存中…';
      api('/merchant/store', {
        method: 'PUT',
        body: {
          name: name,
          announcement: announcement,
          openTime: open,
          closeTime: close,
          defaultDiners: diners,
          paymentMode: document.getElementById('storePay').value
        }
      }).then(function (data) {
        state.store = data;
        toast('已保存');
        if (state.view === 'settings') { renderSettings(); }
      }).catch(function (error) { toast(error.code ? error.message : '保存结果未知，请刷新后确认'); })
        .finally(function () {
          state.storeSaving = false;
          var currentButton = document.getElementById('saveStore');
          if (currentButton) { currentButton.disabled = false; currentButton.textContent = '保存门店设置'; }
        });
    };
  }

  /* ---------------- 弹层 ---------------- */
  var sheetNode = null;

  /* F-M009：弹层具备对话框语义（role/aria-modal/标题关联）、明确关闭方式、
   * 打开后焦点移入、关闭后焦点回到触发控件；Esc 与系统返回键优先关闭面板。
   * 历史约定：面板打开期间栈顶只保留一个「面板条目」。程序关闭时延迟到
   * 空闲再消费该条目——若期间又打开了新面板（保存后重开），条目被复用而不
   * 重复压栈，从而避免 追加 pushState 与排队 back() 的竞态。 */
  var sheetReturnFocus = null;
  var sheetHistoryActive = false;
  var sheetExpectPop = false;
  var sheetPopTimer = null;

  function scheduleSheetHistoryPop() {
    if (sheetPopTimer) { return; }
    sheetPopTimer = setTimeout(function () {
      sheetPopTimer = null;
      if (sheetNode || !sheetHistoryActive) { return; }   // 已被新面板复用
      sheetHistoryActive = false;
      sheetExpectPop = true;
      try { history.back(); } catch (error) {}
    }, 0);
  }

  function openSheet(inner) {
    closeSheet();
    sheetReturnFocus = document.activeElement;
    sheetNode = document.createElement('div');
    sheetNode.className = 'sheet';
    sheetNode.setAttribute('role', 'dialog');
    sheetNode.setAttribute('aria-modal', 'true');
    sheetNode.innerHTML = '<button type="button" class="sheet-close" aria-label="关闭面板" data-sheet-close>' + ICONS.close + '</button>' + inner;
    var title = sheetNode.querySelector('h3, h4');
    if (title) {
      if (!title.id) { title.id = 'sheet-title-' + randomId().slice(0, 8); }
      sheetNode.setAttribute('aria-labelledby', title.id);
    }
    document.body.appendChild(sheetNode);
    $mask.classList.add('show');
    requestAnimationFrame(function () { sheetNode.classList.add('show'); });
    $mask.onclick = closeSheet;
    sheetNode.querySelector('[data-sheet-close]').onclick = closeSheet;
    if (!sheetHistoryActive) {
      try { history.pushState({ somniaSheet: true }, ''); sheetHistoryActive = true; } catch (error) {}
    }
    var focusTarget = sheetNode.querySelector('input:not([type=hidden]), select, textarea') || sheetNode.querySelector('[data-sheet-close]');
    if (focusTarget) { try { focusTarget.focus({ preventScroll: true }); } catch (error) {} }
    return sheetNode;
  }

  function hideSheetNode() {
    var node = sheetNode;
    node.classList.remove('show');
    $mask.classList.remove('show');
    sheetNode = null;
    setTimeout(function () { if (node.parentNode) { node.parentNode.removeChild(node); } }, 220);
    if (sheetReturnFocus && document.contains(sheetReturnFocus)) {
      try { sheetReturnFocus.focus({ preventScroll: true }); } catch (error) {}
    }
    sheetReturnFocus = null;
  }

  function closeSheet() {
    if (!sheetNode) { return; }
    hideSheetNode();
    scheduleSheetHistoryPop();
  }

  window.addEventListener('popstate', function () {
    if (sheetExpectPop) { sheetExpectPop = false; return; }
    if (sheetHistoryActive && sheetNode) {
      sheetHistoryActive = false;
      hideSheetNode();
    }
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && sheetNode) { closeSheet(); }
  });

  /* ---------------- 数据加载 ---------------- */
  function loadStore() {
    return api('/merchant/store').then(function (data) { state.store = data; });
  }

  function refreshOrders(append) {
    var tab = state.orderTab, sequence = ++state.orderRequest;
    var targetPage = append ? state.orderPage + 1 : state.orderPage;
    var startPage = append ? targetPage : 1;
    state.orderLoading = true; state.orderError = '';
    function read(page, collected) {
      return api('/merchant/orders?status=' + encodeURIComponent(tab) + '&pageSize=20&page=' + page).then(function (data) {
        collected = collected.concat(data.list || []);
        if (!append && page < targetPage && collected.length < data.total) { return read(page + 1, collected); }
        return { list: collected, total: data.total, page: page };
      });
    }
    return read(startPage, []).then(function (data) {
      if (sequence !== state.orderRequest || tab !== state.orderTab) { return; }
      state.orders = append ? state.orders.concat(data.list) : data.list;
      state.orderPage = data.page; state.orderTotal = data.total; state.orderLoaded = true;
    }).catch(function (error) {
      if (sequence === state.orderRequest && tab === state.orderTab) {
        state.orderError = (state.orderLoaded ? '刷新失败，显示的是上次结果：' : '订单加载失败：') + error.message;
      }
      throw error;
    }).finally(function () {
      if (sequence === state.orderRequest) { state.orderLoading = false; }
    });
  }

  function refreshCounts() {
    return api('/merchant/orders/summary').then(function (data) {
      state.counts = data;
      var pending = data.pending_accept || 0;
      var pill = document.getElementById('pendingPill');
      if (pill) {
        pill.textContent = '待接单 ' + pending;
        pill.classList.toggle('alert', pending > 0);
      }
      var badge = document.querySelector('[data-order-badge]');
      if (badge) { badge.textContent = pending; badge.hidden = !pending; }
    });
  }

  function loadDishes() {
    return Promise.all([api('/merchant/dishes'), api('/merchant/categories')]).then(function (results) {
      state.dishes = results[0].list || [];
      state.categories = results[1].list || [];
      if (state.view === 'dishes') { renderDishes(); }
    });
  }

  function loadTables() {
    return api('/merchant/tables').then(function (data) {
      state.tables = data.list || [];
      if (state.view === 'tables') { renderTables(); }
    });
  }

  function loadStats() {
    var request = ++state.statsRequest;
    var from = state.statsFrom, to = state.statsTo;
    state.statsLoading = true;
    state.statsError = '';
    if (state.view === 'stats') { renderStats(); }
    return Promise.all([
      api('/merchant/stats/summary'),
      api('/merchant/stats/dishes/top?range=today&limit=10'),
      api('/merchant/stats/dishes/top?range=7d&limit=10'),
      api('/merchant/stats/revenue' + (from && to ? '?from=' + encodeURIComponent(from) + '&to=' + encodeURIComponent(to) : ''))
    ]).then(function (results) {
      if (request !== state.statsRequest) { return; }
      state.summary = results[0];
      state.topToday = results[1].list || [];
      state.topWeek = results[2].list || [];
      state.revenue = results[3];
      state.statsFrom = results[3].from;
      state.statsTo = results[3].to;
    }).catch(function (error) {
      if (request === state.statsRequest) { state.statsError = error.code === 4030 ? '无权查看营业统计' : '统计加载失败：' + error.message; }
    }).finally(function () {
      if (request !== state.statsRequest) { return; }
      state.statsLoading = false;
      if (state.view === 'stats') { renderStats(); }
    });
  }

  function loadView() {
    if (state.view === 'orders') { refreshOrders().then(renderCurrentOrders).catch(renderCurrentOrders); refreshCounts().catch(function () {}); }
    else if (state.view === 'dishes') { loadDishes().catch(function (error) { toast(error.message); }); }
    else if (state.view === 'tables') { loadTables().catch(function (error) { toast(error.message); }); }
    else if (state.view === 'calls') { loadCalls(); }
    else if (state.view === 'stats') { loadStats(); }
    else if (state.view === 'settings') {
      // Do not overwrite fields if the user started editing while the refresh was in flight.
      var fields = ['storeName', 'storeAnnouncement', 'storeOpen', 'storeClose', 'storeDiners', 'storePay'];
      var before = fields.map(function (id) { var node = document.getElementById(id); return node && node.value; });
      loadStore().then(function () {
        if (state.view !== 'settings' || state.storeSaving) { return; }
        var unchanged = fields.every(function (id, index) { var node = document.getElementById(id); return node && node.value === before[index]; });
        if (unchanged) { renderSettings(); }
      }).catch(function (error) { toast('门店设置刷新失败：' + error.message); });
    }
  }

  /* ---------------- 前台事件轮询与待接单对账 ---------------- */
  function pendingOrders(page, all) {
    return api('/merchant/orders?status=pending_accept&pageSize=100&page=' + page).then(function (data) {
      all = all.concat(data.list || []);
      return all.length < data.total && (data.list || []).length ? pendingOrders(page + 1, all) : all;
    });
  }

  function reconcilePending() {
    return pendingOrders(1, []).then(function (orders) {
      var next = {};
      orders.forEach(function (order) { next[order.orderId] = true; });
      var added = state.pendingIds === null ? 0 : Object.keys(next).filter(function (id) { return !state.pendingIds[id]; }).length;
      state.pendingIds = next;
      if (added) { notifyNewOrder(added); }
    });
  }

  function reconcileCalls() {
    return api('/merchant/service-calls?status=pending').then(function (data) {
      var next = {};
      (data.list || []).forEach(function (call) { next[call.id] = true; });
      var added = state.callIds === null ? 0 : Object.keys(next).filter(function (id) { return !state.callIds[id]; }).length;
      state.callIds = next;
      var badge = document.querySelector('[data-call-badge]');
      if (badge) { var count = Object.keys(next).length; badge.textContent = count; badge.hidden = !count; }
      if (added) { notifyServiceCalls(added); }
    });
  }

  function drainEvents() {
    return api('/merchant/orders/events?since=' + state.cursor).then(function (data) {
      var events = data.events || [];
      // Advance only after the current pending list and badge were fetched successfully.
      return Promise.all([reconcilePending(), refreshCounts()]).then(function () {
        state.cursor = data.cursor;
        if (events.length === 100 && state.cursor) { return drainEvents(); }
      });
    });
  }

  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(tick, 5000);
    tick();
  }

  function stopPolling() {
    if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  }

  function tick() {
    if (!state.token || state.polling || document.hidden) { return; }
    state.polling = true;
    Promise.all([drainEvents(), reconcileCalls().catch(function () {})]).then(function () {
      if (state.view === 'orders' && !state.orderLoading) { return refreshOrders().then(renderCurrentOrders); }
      if (state.view === 'calls' && !state.callLoading) { return loadCalls(); }
    }).catch(function () {
      // Keep the previous cursor and snapshot; the next tick retries reconciliation.
    }).finally(function () { state.polling = false; });
  }

  document.addEventListener('visibilitychange', function () { if (!document.hidden) { tick(); } });
  window.addEventListener('online', tick);

  /* ---------------- 启动 ---------------- */
  function boot() {
    var stored = null, session = savedSession();
    try { stored = localStorage.getItem(TOKEN_KEY); } catch (e) {}
    if (session) { stored = session.accessToken; }
    if (!stored) { renderLogin(''); return; }
    state.token = stored;
    api('/auth/merchant/me').then(function (data) {
      state.user = data.user;
      return loadStore();
    }).then(function () {
      return Promise.all([refreshCounts(), refreshOrders(), loadTables(), reconcilePending(), reconcileCalls().catch(function () {})]);
    }).then(function () {
      state.view = 'orders';
      render();
      startPolling();
    }).catch(function (error) {
      if (!state.token) { return; }
      stopPolling();
      $app.innerHTML = '<div class="login"><h2>暂时无法连接</h2><p>' + esc(error.message) + '</p><button class="btn-block" id="retryBoot">重试</button><button class="btn-line" id="offlineLogout">退出本机</button></div>';
      document.getElementById('retryBoot').onclick = boot;
      document.getElementById('offlineLogout').onclick = logout;
    });
  }

  recoverJournal().then(boot).catch(function (error) {
    $app.innerHTML = '<div class="login"><h2>暂时无法恢复登录</h2><p>' + esc(error.message) + '</p><button class="btn-block" id="retryJournal">重试</button></div>';
    document.getElementById('retryJournal').onclick = function () { window.location.reload(); };
  });
})();

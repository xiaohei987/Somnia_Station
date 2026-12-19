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
  var inApp = document.documentElement.classList.contains('station-app');
  var ICONS = {
    orders: icon('<path d="M7 3h10a1 1 0 0 1 1 1v16l-3-2-3 2-3-2-3 2V4a1 1 0 0 1 1-1Z"/>' +
      '<path d="M9 8h6M9 12h6"/>'),
    dishes: icon('<path d="M4 11h16a8 8 0 0 1-16 0Z"/><path d="M12 11V7"/><path d="M9 4c0-1 1.5-1.5 3-1.5S15 3 15 4"/>'),
    tables: icon('<path d="M4 10h16"/><path d="M6 10v9M18 10v9"/><path d="M9 10V6a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v4"/>'),
    calls: icon('<path d="M13 4a5 5 0 0 0-5 5v3l-2 4h14l-2-4V9a5 5 0 0 0-5-5Z"/><path d="M10.6 20a2 2 0 0 0 2.8 0"/>'),
    stats: icon('<path d="M5 20V10M12 20V4M19 20v-6"/>'),
    test: icon('<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M8 15h8"/>'),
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
    authEpoch: 0,
    user: null,
    store: null,
    storeError: '',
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
    dishesLoaded: false,
    dishesLoading: false,
    dishesError: '',
    dishesRequest: 0,
    dishKeyword: '',
    dishCategory: '',
    dishBusy: {},
    dishDeleteBusy: {},
    dishMultiSelect: false,
    dishSelected: {},
    dishBatchBusy: false,
    tables: [],
    tablesLoaded: false,
    tablesError: '',
    tablesRequest: 0,
    tableBusy: {},
    calls: [],
    callTab: 'pending',
    callIds: null,
    autoOpenedCalls: {},
    callError: '',
    callActionError: '',
    callLoaded: false,
    callLoading: false,
    callRequest: 0,
    callBusy: {},
    vmqStatus: 'checking',
    vmqMessage: '',
    vmqLocalUp: false,
    vmqCheckedAt: 0,
    vmqLoading: false,
    listenerCheckedAt: 0,
    listenerLoading: false,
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
    eventsBooted: false,
    pendingIds: null,
    polling: false,
    pollTimer: null,
    muted: false,
    lastOrderKey: '',
    checkoutSheet: null,
    checkoutListenerNote: ''
  };

  /* ---------------- 工具 ---------------- */
  function money(cents) { return ((cents || 0) / 100).toFixed(2); }

  // 勿扰是本机偏好，不随门店或账号同步；存储不可用时仍可在当前页面使用。
  try { state.muted = localStorage.getItem('somnia:merchant:muted') === '1'; } catch (e) {}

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
      .catch(function (error) {
        // 浏览器原生的 abort / 断网报错对商家不可读，翻译成可行动的提示
        if (error && error.name === 'AbortError') { throw new Error('请求超时（15 秒无响应），请确认门店电脑上的服务是否在运行'); }
        if (error instanceof TypeError) { throw new Error('网络连接失败，请确认服务是否在运行、手机与门店电脑是否在同一网络'); }
        throw error;
      })
      .then(function (response) {
        return response.json().catch(function () {
          // 网关 502 之类的非 JSON 响应：说明后端没起来，而不是接口出错
          throw new Error('服务响应异常，请确认门店电脑上的服务是否在运行');
        });
      })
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
    var epoch = state.authEpoch;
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
    }).then(function (data) {
      if (!auth && epoch !== state.authEpoch) {
        var stale = new Error('登录状态已更改'); stale.staleSession = true; throw stale;
      }
      return data;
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
    var fields =
        (message ? '<div class="card form-error" role="alert">' + esc(message) + '</div>' : '') +
        '<div class="field"><label for="username">账号</label><input id="username" autocomplete="username" placeholder="请输入账号"></div>' +
        '<div class="field"><label for="password">密码</label><input id="password" type="password" autocomplete="current-password" placeholder="请输入密码"></div>' +
        '<button class="btn-block" id="doLogin">登录</button>';
    $app.innerHTML = inApp ? window.StationLayout.login(fields) :
      '<div class="login">' +
        '<div class="login-mark" aria-hidden="true">S</div><div class="login-eyebrow">SOMNIA STATION</div><h2>欢迎回来</h2>' +
        '<p>Somnia Station · 堂食扫码点餐<br>更换访问地址或端口、清除浏览器数据后需要重新登录。</p>' +
        fields +
        '<p class="muted" style="margin-top:20px;text-align:center">测试员：test / test123? · 演示账号：manager / manager123</p>' +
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
    state.authEpoch++;
    state.booting = false; state.polling = false;
    state.store = null; state.storeError = ''; state.orders = []; state.orderLoaded = false; state.orderPage = 1;
    state.orderTotal = 0; state.orderError = ''; state.orderRequest++;
    state.counts = {}; state.dishes = []; state.categories = []; state.tables = [];
    state.dishesLoaded = false; state.dishesLoading = false; state.dishesError = ''; state.dishesRequest++;
    state.tablesLoaded = false; state.tablesError = ''; state.tablesRequest++;
    state.calls = []; state.callIds = null; state.autoOpenedCalls = {}; state.callLoaded = false; state.callError = ''; state.callActionError = ''; state.callRequest++;
    state.summary = null; state.topToday = []; state.topWeek = []; state.revenue = null;
    state.statsFrom = ''; state.statsTo = ''; state.statsError = ''; state.statsLoading = false; state.statsRequest++;
    state.checkoutSheet = null; state.checkoutListenerNote = '';
  }

  function clearLogin(message) {
    var previous = savedSession();
    state.token = null; state.user = null; state.cursor = 0; state.pendingIds = null; state.eventsBooted = false;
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
    function updateLogoutMessage(message) {
      if (!savedSession() && !state.token && attempt === loginAttempt) {
        var alert = $app.querySelector('.login .form-error');
        if (alert) { alert.textContent = message; }
      }
    }
    request.then(function (data) {
      updateLogoutMessage(data.serverRevoked ? '已退出，当前设备会话已撤销' : '已退出本机；无法确认服务端会话是否撤销');
    }).catch(function () {
      updateLogoutMessage('已退出本机；无法确认服务端会话是否撤销');
    }).finally(function () { loggingOut = false; });
  }

  window.addEventListener('storage', function (event) {
    if (event.key === SESSION_KEY && event.oldValue && !event.newValue && state.token) {
      try { journal('delete', JSON.parse(event.oldValue)).catch(function () {}); } catch (e) {}
      state.token = null; state.user = null; state.cursor = 0; state.pendingIds = null; state.eventsBooted = false;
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
    tabs.push({ key: 'stats', label: '统计', ic: ICONS.stats });
    tabs.push({ key: 'settings', label: '设置', ic: ICONS.settings });
    if (state.user && state.user.isTester) { tabs.push({ key: 'test', label: '测试', ic: ICONS.test }); }
    return tabs;
  }

  function shell(content) {
    var tabs = tabsFor();
    var heading;
    if (inApp) {
      heading = window.StationLayout.shell($app, content, tabs, state, esc);
    } else {
      var pending = (state.counts.pending_accept || 0);
      var html = '' +
        '<header class="topbar"><div class="topbar-inner">' +
          '<div class="meta"><h1>' + esc(state.store ? state.store.name : '门店') + '</h1>' +
          '<div class="sub">' + esc(state.user ? state.user.displayName : '') + ' · ' +
          // 测试环境标识与 Android 布局（android.js shell）同一规则：显示名已是「测试员」时不再重复。
          (state.user && state.user.isTester
            ? (state.user.displayName === '测试员' ? '测试环境' : '测试员 · 测试环境')
            : '商家') + '</div></div>' +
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

      var page = $app.querySelector('.page');
      if (page) {
        var titles = { orders: '订单', dishes: '菜品', tables: '桌台', calls: '服务呼叫', stats: '营业统计', settings: '设置', test: '测试工具' };
        var descriptions = { orders: '及时处理每一笔订单', dishes: '管理菜品与供应状态', tables: '查看桌台使用情况', calls: '及时响应顾客需求', stats: '掌握门店经营情况', settings: '管理门店基本信息', test: '生成和检查隔离测试数据' };
        heading = document.createElement('div');
        heading.className = 'page-heading';
        heading.innerHTML = '<div><h2>' + titles[state.view] + '</h2><p>' + descriptions[state.view] + '</p></div>';
        page.insertBefore(heading, page.firstChild);
        if (state.view === 'orders') { heading.appendChild(document.getElementById('refreshOrders')); }
      }
    }

    if (heading && state.view === 'calls') {
      var vmqIndicator = document.createElement('button');
      vmqIndicator.type = 'button';
      vmqIndicator.id = 'vmqIndicator';
      vmqIndicator.setAttribute('aria-live', 'polite');
      vmqIndicator.setAttribute('role', 'switch');
      vmqIndicator.onclick = toggleListener;
      heading.appendChild(vmqIndicator);
      updateVmqIndicator();
    }

    document.getElementById('logoutBtn').onclick = function () { logout(); };
    document.getElementById('pendingPill').onclick = function () {
      state.view = 'orders'; state.orderTab = 'pending_accept'; state.orders = []; state.orderPage = 1; state.orderLoaded = false; reloadOrders();
    };
    Array.prototype.forEach.call($app.querySelectorAll('.tabbar button'), function (button) {
      button.onclick = function () {
        if (inApp) { window.scrollTo(0, 0); }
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
    else if (state.view === 'test' && state.user && state.user.isTester) { renderTestTools(); }
  }

  var TEST_LIMITS = { count: 20, quantity: 99, price: 10000000, seats: 50 };

  function testInt(raw, label, max, min) {
    var text = String(raw == null ? '' : raw).trim();
    if (!text) { return { value: null }; }
    var value = parseInt(text, 10);
    if (!/^\d+$/.test(text) || value < (min || 0) || value > max) { return { error: label + '须为 ' + (min || 0) + '～' + max + ' 的整数' }; }
    return { value: value };
  }

  function renderTestTools() {
    var pendingKey = 'somnia:tester:pending-operation';
    shell('<div class="page test-page"><div class="test-feedback"><p id="testResult" role="status" aria-live="polite"></p><button class="btn-line" id="testRecover" hidden>查询或重试未完成操作</button></div>' +
      '<div class="test-intro"><span class="test-intro-label">测试环境</span><h2>测试工具箱</h2><p>在隔离的测试门店中准备数据、检查能力和验证流程。</p></div>' +
      '<section class="card settings-card test-section"><div class="test-section-heading"><div><span class="test-eyebrow">DATA SETUP</span><h3>测试数据</h3><p>选择快捷生成，或展开下方表单自定义场景。</p></div></div>' +
      '<div class="test-quick-actions">' +
      '<button class="btn-line" data-test-action="examples">生成菜品和桌台</button> ' +
      '<button class="btn-line" data-test-action="orders">生成不同状态订单</button> ' +
      '<button class="btn-line" data-test-action="call">生成服务呼叫</button></div>' +
      '<div class="test-form-heading">自定义生成 <span>按需填写参数</span></div>' +
      '<details class="test-form" data-test-form="examples"><summary>详细生成菜品和桌台</summary>' +
        '<div class="field"><label for="testDishName">菜品名称</label><input id="testDishName" type="text" maxlength="60" placeholder="测试菜品"></div>' +
        '<div class="field"><label for="testDishPrice">菜品单价（分）</label><input id="testDishPrice" type="number" inputmode="numeric" min="0" step="1" placeholder="1200"></div>' +
        '<div class="field"><label for="testDishCategory">所属分类</label><input id="testDishCategory" type="text" maxlength="60" list="testCategoryOptions" placeholder="留空新建「测试分类」，输入现有分类名则加入该分类"><datalist id="testCategoryOptions"></datalist></div>' +
        '<div class="field"><label class="spec-check"><input id="testDishOnSale" type="checkbox" checked> 在售（取消勾选则生成下架菜品）</label></div>' +
        '<div class="field"><label for="testDishCount">菜品生成数量（1～20）</label><input id="testDishCount" type="number" inputmode="numeric" min="1" max="20" step="1" placeholder="1"></div>' +
        '<div class="field"><label for="testTableName">桌台名称（多张时作为前缀）</label><input id="testTableName" type="text" maxlength="60" placeholder="测试桌"></div>' +
        '<div class="field"><label for="testTableSeats">座位数（1～50）</label><input id="testTableSeats" type="number" inputmode="numeric" min="1" max="50" step="1" placeholder="4"></div>' +
        '<div class="field"><label for="testTableCount">桌台生成数量（1～20）</label><input id="testTableCount" type="number" inputmode="numeric" min="1" max="20" step="1" placeholder="1"></div>' +
        '<button class="btn-line" data-test-submit="examples">按参数生成菜品和桌台</button></details>' +
      '<details class="test-form" data-test-form="orders"><summary>详细生成订单</summary>' +
        '<div class="field"><label for="testOrderTable">桌台</label><select id="testOrderTable"><option value="">缺省（第一张可用桌）</option></select></div>' +
        '<div class="field"><label>菜品与数量（不勾选则取第一道在售菜品，数量 1）</label><div id="testDishPicker" class="test-picker"></div></div>' +
        '<div class="field"><label>订单状态与笔数（不勾选则四种状态各 1 笔）</label><div id="testStatusPicker" class="test-picker"></div></div>' +
        '<div class="field"><label for="testOrderNote">订单备注</label><input id="testOrderNote" type="text" maxlength="200" placeholder="测试订单"></div>' +
        '<button class="btn-line" data-test-submit="orders">按参数生成订单</button></details>' +
      '<details class="test-form" data-test-form="call"><summary>详细生成服务呼叫</summary>' +
        '<div class="field"><label for="testCallKind">呼叫类型</label><select id="testCallKind"><option value="">缺省（呼叫服务）</option><option value="service">呼叫服务</option><option value="bill">需要账单</option><option value="water">需要加水</option></select></div>' +
        '<div class="field"><label for="testCallNote">备注</label><input id="testCallNote" type="text" maxlength="200" placeholder="测试呼叫"></div>' +
        '<div class="field"><label for="testCallCount">生成数量（1～20）</label><input id="testCallCount" type="number" inputmode="numeric" min="1" max="20" step="1" placeholder="1"></div>' +
        '<button class="btn-line" data-test-submit="call">按参数生成呼叫</button></details></section>' +
      '<section class="card settings-card test-section"><div class="test-section-heading"><div><span class="test-eyebrow">DEVICE CHECK</span><h3>能力检查</h3><p>确认服务连接与提醒是否可用。</p></div></div><div class="test-check-actions"><button class="btn-line" id="testConnection">检查服务连接</button>' +
      '<button class="btn-line" id="testAlert">检查提醒能力</button></div></section>' +
      '<section class="card settings-card test-section test-danger"><div class="test-section-heading"><div><span class="test-eyebrow">RESET</span><h3>重置测试数据</h3></div></div><p>将清除测试门店订单、呼叫、桌台、菜品、分类、相关会话和统计来源（含按参数生成的数据），恢复示例数据及门店名称、公告和营业状态；保留测试账号和登录会话。</p>' +
      '<button class="btn-line danger-text" data-test-action="reset">重置测试数据</button></section></div>');
    var result = document.getElementById('testResult');
    var recover = document.getElementById('testRecover');
    var STATUS_OPTIONS = [['pending_accept', '待接单'], ['cooking', '制作中'], ['completed', '已完成'], ['cancelled', '已取消']];
    function pending() { try { return JSON.parse(localStorage.getItem(pendingKey) || 'null'); } catch (e) { return null; } }
    function showPending() { recover.hidden = !pending(); if (!recover.hidden) { result.textContent = '上次操作结果未知，请先查询或重试。'; } }
    function setBusy(disabled) {
      Array.prototype.forEach.call($app.querySelectorAll('[data-test-action], [data-test-submit]'), function (b) { b.disabled = disabled; });
      recover.disabled = disabled;
    }
    function send(operation) {
      result.textContent = '正在处理…';
      setBusy(true);
      api('/merchant/test-tools/operations', { method: 'POST', body: operation }).then(function (data) {
        localStorage.removeItem(pendingKey); result.textContent = data.message; recover.hidden = true;
      }).catch(function (error) {
        if (error.code && error.code !== 5000) {
          localStorage.removeItem(pendingKey); result.textContent = error.message || '操作失败'; recover.hidden = true;
        } else {
          result.textContent = (error.message || '操作失败') + '；结果可能未知，请使用同一请求查询或重试。'; recover.hidden = false;
        }
      }).finally(function () { setBusy(false); });
    }
    function populateExamplesForm() {
      document.getElementById('testCategoryOptions').innerHTML = (state.categories || []).map(function (category) {
        return '<option value="' + esc(category.name) + '">';
      }).join('');
    }
    function populateOrdersForm() {
      var tableSelect = document.getElementById('testOrderTable');
      var tables = state.tables || [];
      var tableSignature = JSON.stringify(tables.map(function (t) { return [t.id, t.name, t.seats]; }));
      if (tableSelect.getAttribute('data-signature') !== tableSignature) {
        tableSelect.setAttribute('data-signature', tableSignature);
        var current = tableSelect.value;
        tableSelect.innerHTML = '<option value="">缺省（第一张可用桌）</option>' + tables.map(function (t) {
          return '<option value="' + esc(t.id) + '">' + esc(t.name + '（' + t.seats + ' 座）') + '</option>';
        }).join('');
        tableSelect.value = current;
      }
      var picker = document.getElementById('testDishPicker');
      var dishes = state.dishes || [];
      var dishSignature = JSON.stringify(dishes.map(function (d) { return [d.id, d.name, d.price, d.status]; }));
      if (picker.getAttribute('data-signature') !== dishSignature) {
        picker.setAttribute('data-signature', dishSignature);
        picker.innerHTML = dishes.length ? dishes.map(function (dish) {
          var label = dish.name + '（' + money(dish.price) + ' 元' +
            (dish.status === 'on' ? '' : '，' + (dish.status === 'soldout' ? '售罄' : '下架')) + '）';
          return '<label class="test-dish-row"><input type="checkbox" data-test-dish="' + esc(dish.id) + '"><span>' + esc(label) + '</span></label>' +
            '<div class="test-dish-config" data-test-dish-config="' + esc(dish.id) + '" hidden>' +
            '<label>数量（1～99）<input type="number" inputmode="numeric" min="1" max="99" step="1" data-test-dish-qty="' + esc(dish.id) + '" placeholder="1"></label>' +
            '<label>单价覆盖（分，留空用菜单价）<input type="number" inputmode="numeric" min="0" step="1" data-test-dish-price="' + esc(dish.id) + '" placeholder="' + dish.price + '"></label></div>';
        }).join('') : '<p class="muted">测试门店暂无菜品，请先用上方按钮生成。</p>';
      }
      var statusPicker = document.getElementById('testStatusPicker');
      if (!statusPicker.getAttribute('data-filled')) {
        statusPicker.setAttribute('data-filled', '1');
        statusPicker.innerHTML = STATUS_OPTIONS.map(function (option) {
          return '<div class="test-status-row"><label class="test-dish-row"><input type="checkbox" data-test-status="' + option[0] + '"><span>' + option[1] + '</span></label>' +
            '<input type="number" inputmode="numeric" min="1" max="20" step="1" data-test-status-count="' + option[0] + '" placeholder="1" disabled aria-label="' + option[1] + '笔数"></div>';
        }).join('');
      }
    }
    function ensureFormData(name) {
      if (name === 'call') { return; }
      var loads = name === 'orders' ? [loadTables(), loadDishes()] : [loadDishes()];
      Promise.all(loads).then(function () {
        if (name === 'orders') { populateOrdersForm(); } else { populateExamplesForm(); }
      }).catch(function (error) {
        result.textContent = '详细表单数据加载失败：' + (error.message || '网络错误') + '；可收起后重新展开重试，或直接使用一键生成。';
      });
    }
    function collectExamplesParams() {
      var params = {};
      var name = document.getElementById('testDishName').value.trim();
      if (name) { params.dishName = name; }
      var price = testInt(document.getElementById('testDishPrice').value, '菜品单价', TEST_LIMITS.price);
      if (price.error) { return price; }
      if (price.value !== null) { params.dishPriceCents = price.value; }
      var category = document.getElementById('testDishCategory').value.trim();
      if (category) { params.dishCategory = category; }
      if (!document.getElementById('testDishOnSale').checked) { params.dishOnSale = false; }
      var count = testInt(document.getElementById('testDishCount').value, '菜品生成数量', TEST_LIMITS.count, 1);
      if (count.error) { return count; }
      if (count.value !== null) { params.dishCount = count.value; }
      var tableName = document.getElementById('testTableName').value.trim();
      if (tableName) { params.tableName = tableName; }
      var seats = testInt(document.getElementById('testTableSeats').value, '座位数', TEST_LIMITS.seats, 1);
      if (seats.error) { return seats; }
      if (seats.value !== null) { params.tableSeats = seats.value; }
      var tableCount = testInt(document.getElementById('testTableCount').value, '桌台生成数量', TEST_LIMITS.count, 1);
      if (tableCount.error) { return tableCount; }
      if (tableCount.value !== null) { params.tableCount = tableCount.value; }
      return { value: params };
    }
    function collectOrdersParams() {
      var params = {};
      var tableId = document.getElementById('testOrderTable').value;
      if (tableId) { params.tableId = tableId; }
      var items = [];
      var dishError = null;
      Array.prototype.forEach.call($app.querySelectorAll('[data-test-dish]:checked'), function (checkbox) {
        if (dishError) { return; }
        var dishId = checkbox.getAttribute('data-test-dish');
        var item = { dishId: dishId };
        var qty = testInt(document.querySelector('[data-test-dish-qty="' + dishId + '"]').value, '菜品数量', TEST_LIMITS.quantity, 1);
        var price = qty.error ? qty : testInt(document.querySelector('[data-test-dish-price="' + dishId + '"]').value, '单价覆盖', TEST_LIMITS.price);
        if (price.error) { dishError = price.error; return; }
        if (qty.value !== null) { item.quantity = qty.value; }
        if (price.value !== null) { item.priceCents = price.value; }
        items.push(item);
      });
      if (dishError) { return { error: dishError }; }
      if (items.length) { params.items = items; }
      var statuses = [];
      var statusError = null;
      Array.prototype.forEach.call($app.querySelectorAll('[data-test-status]:checked'), function (checkbox) {
        if (statusError) { return; }
        var status = checkbox.getAttribute('data-test-status');
        var count = testInt(document.querySelector('[data-test-status-count="' + status + '"]').value, '状态笔数', TEST_LIMITS.count, 1);
        if (count.error) { statusError = count.error; return; }
        statuses.push(count.value === null ? { status: status } : { status: status, count: count.value });
      });
      if (statusError) { return { error: statusError }; }
      if (statuses.length) { params.statuses = statuses; }
      var note = document.getElementById('testOrderNote').value.trim();
      if (note) { params.note = note; }
      return { value: params };
    }
    function collectCallParams() {
      var params = {};
      var kind = document.getElementById('testCallKind').value;
      if (kind) { params.kind = kind; }
      var note = document.getElementById('testCallNote').value.trim();
      if (note) { params.note = note; }
      var count = testInt(document.getElementById('testCallCount').value, '生成数量', TEST_LIMITS.count, 1);
      if (count.error) { return count; }
      if (count.value !== null) { params.callCount = count.value; }
      return { value: params };
    }
    function formParams(action) {
      var collected = action === 'examples' ? collectExamplesParams() : action === 'orders' ? collectOrdersParams() : collectCallParams();
      if (collected.error) { result.textContent = collected.error; return null; }
      return collected.value;
    }
    Array.prototype.forEach.call($app.querySelectorAll('details[data-test-form]'), function (details) {
      details.addEventListener('toggle', function () {
        if (details.open) { ensureFormData(details.getAttribute('data-test-form')); }
      });
    });
    document.getElementById('testDishPicker').addEventListener('change', function (event) {
      var checkbox = event.target.closest('[data-test-dish]');
      if (!checkbox) { return; }
      var config = document.querySelector('[data-test-dish-config="' + checkbox.getAttribute('data-test-dish') + '"]');
      if (config) { config.hidden = !checkbox.checked; }
    });
    document.getElementById('testStatusPicker').addEventListener('change', function (event) {
      var checkbox = event.target.closest('[data-test-status]');
      if (!checkbox) { return; }
      var count = document.querySelector('[data-test-status-count="' + checkbox.getAttribute('data-test-status') + '"]');
      if (count) { count.disabled = !checkbox.checked; }
    });
    Array.prototype.forEach.call($app.querySelectorAll('[data-test-submit]'), function (button) {
      button.onclick = function () {
        if (pending()) { showPending(); return; }
        var action = button.getAttribute('data-test-submit');
        var params = formParams(action);
        if (!params) { return; }
        var operation = { action: action, requestId: 'test_' + randomId() };
        if (Object.keys(params).length) { operation.params = params; }
        localStorage.setItem(pendingKey, JSON.stringify(operation));
        send(operation);
      };
    });
    Array.prototype.forEach.call($app.querySelectorAll('[data-test-action]'), function (button) {
      button.onclick = function () {
        if (pending()) { showPending(); return; }
        var action = button.getAttribute('data-test-action');
        if (action === 'reset' && !window.confirm('确认清除测试门店订单、呼叫、桌台、菜品、分类、相关会话及统计来源（含按参数生成的数据），并恢复示例数据和门店名称、公告、营业状态？')) { return; }
        var operation = { action: action, requestId: 'test_' + randomId() };
        localStorage.setItem(pendingKey, JSON.stringify(operation)); send(operation);
      };
    });
    recover.onclick = function () {
      var operation = pending(); if (!operation) { showPending(); return; }
      result.textContent = '正在查询…'; recover.disabled = true;
      api('/merchant/test-tools/operations/' + encodeURIComponent(operation.requestId)).then(function (data) {
        localStorage.removeItem(pendingKey); result.textContent = data.result.message; recover.hidden = true;
      }).catch(function (error) {
        if (error.code === 4040) { send(operation); }
        else { result.textContent = (error.message || '查询失败') + '；请联网后重试。'; }
      }).finally(function () { recover.disabled = false; });
    };
    document.getElementById('testConnection').onclick = function () {
      result.textContent = '正在检查服务连接…';
      api('/merchant/store').then(function () { result.textContent = '商家服务连接可用。'; }).catch(function (error) { result.textContent = '服务不可用或无法判断：' + (error.message || '网络错误'); });
    };
    document.getElementById('testAlert').onclick = function () {
      var notification = typeof Notification === 'undefined' ? '通知不受支持' : '通知权限：' + Notification.permission;
      var vibration = typeof navigator.vibrate === 'function' ? '设备支持振动接口，实际振动无法确认' : '振动不受支持';
      result.textContent = notification + '；' + vibration + '；后台推送和声音是否可用无法仅通过此检查确认。';
    };
    showPending();
  }

  /* ---------------- 订单 ---------------- */
  function renderOrders() {
    var counts = state.counts || {};
    var segHtml = ORDER_TABS.map(function (tab) {
      var count = tab.key === 'pending_all' ? (counts.pendingTotal || 0) : (counts[tab.key] || 0);
      return '<button data-tab="' + tab.key + '" aria-pressed="' + (state.orderTab === tab.key) + '" class="' + (state.orderTab === tab.key ? 'active' : '') + '">' +
        (inApp ? '<b data-metric="' + (tab.key === 'pending_all' ? 'pendingTotal' : tab.key) + '">' + count + '</b><span>' + tab.label + '</span>'
          : tab.label + (count ? ' ' + count : '')) + '</button>';
    }).join('');
    var body = state.orders.map(orderCard).join('');
    if (!state.orderLoaded && state.orderLoading) { body = '<div class="empty" role="status">正在加载订单…</div>'; }
    else if (!state.orders.length && !state.orderError) { body = '<div class="empty">' + emptyIcon() + '<p>暂无订单</p></div>'; }
    if (state.orderError) { body = '<div class="card" role="alert">' + esc(state.orderError) + ' <button class="chip" id="retryOrders">重试</button></div>' + body; }
    if (state.orderLoaded && state.orders.length < state.orderTotal) {
      body += '<button class="btn-line" id="moreOrders"' + (state.orderLoading ? ' disabled' : '') + '>' + (state.orderLoading ? '加载中…' : '加载更多') + '</button>';
    }
    shell('<div class="page orders-page" aria-busy="' + state.orderLoading + '"><div class="seg" id="orderSeg">' + segHtml + '</div>' +
      '<button class="chip order-refresh" id="refreshOrders"' + (state.orderLoading ? ' disabled' : '') + '><span aria-hidden="true">↻</span> 刷新</button>' +
      '<p class="orders-hint">仅显示近两天订单（今天与昨天），更早的历史订单不再展示。</p>' + body + '</div>');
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
      return '<div class="row"><span class="item-name">' + esc(item.name + (item.specs && item.specs.length ? '（' + item.specs.join(' / ') + '）' : '')) + '</span><span class="item-quantity">×' + item.quantity + '</span><b>¥' + money(item.subtotal) + '</b></div>';
    }).join('');
    var note = order.note ? '<div class="note">备注：' + esc(order.note) + '</div>' : '';
    var reject = order.rejectReason ? '<div class="note">拒单原因：' + esc(order.rejectReason) + '</div>' : '';
    var ops = '';
    var disabled = state.orderBusy[order.orderId] ? ' disabled' : '';
    if (order.status === 'pending_pay') {
      ops = '<button class="danger" data-act="reject" data-id="' + esc(order.orderId) + '"' + disabled + '>拒单</button>' +
        '<button class="primary" data-act="pay" data-id="' + esc(order.orderId) + '"' + disabled + '>确认收款</button>';
    } else if (order.status === 'pending_accept') {
      ops = '<button class="danger" data-act="reject" data-id="' + esc(order.orderId) + '"' + disabled + '>拒单</button>' +
        '<button class="primary" data-act="accept" data-id="' + esc(order.orderId) + '"' + disabled + '>接单</button>';
    } else if (order.status === 'cooking') {
      ops = '<button class="dark" data-act="complete" data-id="' + esc(order.orderId) + '"' + disabled + '>出餐完成</button>';
    }
    return '' +
      '<div class="card order-card ' + (order.status === 'pending_accept' || order.status === 'pending_pay' ? 'urgent' : '') + '">' +
        '<div class="card-head">' +
          '<div class="order-identity"><span class="table">' + esc(order.diningType === 'takeaway' ? '打包自取 · ' + order.pickupNo : (order.table ? order.table.name : '—')) + '</span>' +
          '<span class="when">下单时间：' + timeText(order.createdAt) + '</span></div>' +
          statusTag(order.status) +
        '</div>' +
        '<div class="items">' + items + '</div>' +
        note + reject +
        '<div class="order-footer"><div class="amount"><span>合计：</span><b>¥' + money(order.amount.total) + '</b></div>' +
        (ops ? '<div class="ops">' + ops + '</div>' : '') + '</div>' +
        '<div class="order-meta"><span>' + (order.diningType === 'takeaway' ? '打包自取' : order.diners + ' 人') + ' · 共 ' + order.amount.itemCount + ' 件 · ' + (order.paidAt ? '已收款' : '未收款') + '</span>' +
        '<button class="order-details" data-order-details="' + esc(order.orderId) + '">查看详情 <span aria-hidden="true">›</span></button></div>' +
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

  function finishOrderDetails(sheet, html) {
    var hadFocus = sheet.contains(document.activeElement);
    sheet.innerHTML = html;
    var title = sheet.querySelector('h3');
    if (title) { title.id = sheet.getAttribute('aria-labelledby'); }
    var close = sheet.querySelector('[data-close]');
    close.onclick = closeSheet;
    if (hadFocus) { try { close.focus({ preventScroll: true }); } catch (error) { close.focus(); } }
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
      finishOrderDetails(sheet, '<h3>订单详情</h3><p>订单号：' + esc(order.no) + '<br>' + (order.diningType === 'takeaway' ? '打包自取 · 取餐号：' + esc(order.pickupNo) : '桌台：' + esc(order.table ? order.table.name : '—')) +
        '<br>状态：' + statusTag(order.status) + '<br>收款：' + (order.paidAt ? '已收款（' + esc(timeText(order.paidAt)) + '）' : '未收款') + '<br>下单时间：' + esc(timeText(order.createdAt)) + (order.diningType === 'takeaway' ? '' : '<br>人数：' + order.diners) + '</p>' +
        '<div class="items">' + items + '</div><p>整单备注：' + esc(order.note || '无') + '</p><p>合计：¥' + money(order.amount.total) + '</p>' +
        '<button class="btn-line" data-close>关闭</button>');
    }).catch(function (error) {
      if (sheet !== sheetNode) { return; }
      finishOrderDetails(sheet, '<h3>订单详情</h3><p role="alert">' + esc(error.message) + '</p><button class="btn-line" data-close>关闭</button>');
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
      // 原因选填：选择「其他」时留空也允许直接拒单
      var reason = other || (chosen === '其他' ? '' : chosen);
      if (reason.length > 100 || state.orderBusy[orderId]) { return; }
      this.disabled = true;
      submitOrderAction(orderId, 'reject', reason);
    };
  }

  /* ---------------- 菜品 ---------------- */
  function visibleDishes() {
    return state.dishes.filter(function (dish) {
      return (!state.dishCategory || dish.categoryId === state.dishCategory) &&
        (!state.dishKeyword || dish.name.toLowerCase().indexOf(state.dishKeyword.toLowerCase()) !== -1);
    });
  }

  // 已选集合按当前筛选结果计（切换筛选即清空，正常情况下二者一致）
  function currentSelectedIds() {
    return visibleDishes().filter(function (dish) { return state.dishSelected[dish.id]; }).map(function (dish) { return dish.id; });
  }

  function syncBatchCount() {
    var node = document.getElementById('batchCount');
    if (node) { node.textContent = '已选 ' + currentSelectedIds().length + ' 项'; }
  }

  function setDishSelected(id, checked) {
    if (checked) { state.dishSelected[id] = true; } else { delete state.dishSelected[id]; }
    var row = $app.querySelector('.dish-row[data-dish="' + id + '"]');
    if (row) {
      row.classList.toggle('selected', !!checked);
      var input = row.querySelector('input[data-check]');
      if (input) { input.checked = !!checked; }
    }
    syncBatchCount();
  }

  function setBatchButtonsDisabled(disabled) {
    Array.prototype.forEach.call($app.querySelectorAll('.batch-toolbar button'), function (button) { button.disabled = disabled; });
  }

  function submitBatchStatus(status, label) {
    if (state.dishBatchBusy) { return; }
    var ids = currentSelectedIds();
    if (!ids.length) { toast('请先勾选菜品'); return; }
    if (!window.confirm('将把所选 ' + ids.length + ' 项菜品设为「' + label + '」，状态变更立即影响顾客端，确认？')) { return; }
    state.dishBatchBusy = true;
    setBatchButtonsDisabled(true);
    api('/merchant/dishes/batch-status', { method: 'PATCH', body: { ids: ids, status: status } })
      .then(function (data) {
        var skipped = (data.missing || []).length;
        toast('已更新 ' + data.updated + ' 项' + (skipped ? '、跳过 ' + skipped + ' 项' : ''));
      })
      .catch(function (error) { toast(error.code ? error.message : '操作结果未知，请刷新后确认'); })
      .finally(function () {
        state.dishBatchBusy = false;
        setBatchButtonsDisabled(false);
        // 无论成败都刷新实际状态，与单条状态切换口径一致
        loadDishes().catch(function () { toast('菜品刷新失败，请重试'); });
      });
  }

  function submitBatchDelete() {
    if (state.dishBatchBusy) { return; }
    var ids = currentSelectedIds();
    if (!ids.length) { toast('请先勾选菜品'); return; }
    if (!window.confirm('删除菜品后不可恢复，将删除所选 ' + ids.length + ' 项，确认？')) { return; }
    state.dishBatchBusy = true;
    setBatchButtonsDisabled(true);
    api('/merchant/dishes/batch-delete', { method: 'POST', body: { ids: ids } })
      .then(function (data) {
        var skipped = (data.missing || []).length;
        toast('删除 ' + data.deleted.length + ' 项' + (skipped ? '、跳过 ' + skipped + ' 项' : ''));
        state.dishMultiSelect = false;
        state.dishSelected = {};
      })
      .catch(function (error) { toast(error.code ? error.message : '删除结果未知，请刷新后确认'); })
      .finally(function () {
        state.dishBatchBusy = false;
        setBatchButtonsDisabled(false);
        loadDishes().catch(function () { toast('菜品刷新失败，请重试'); });
      });
  }

  function renderDishes() {
    var multi = state.dishMultiSelect;
    var grouped = {};
    var visible = visibleDishes();
    visible.forEach(function (dish) { (grouped[dish.categoryId] = grouped[dish.categoryId] || []).push(dish); });
    var html = '<div class="page" aria-busy="' + state.dishesLoading + '">' +
      (state.dishesError ? '<div class="card" role="alert">' + esc(state.dishesError) + ' <button class="chip" id="retryDishes">重试</button></div>' : '') +
      (!state.dishesLoaded && !state.dishesError ? '<div class="empty" role="status">正在加载菜品…</div>' : '');
    if (multi) {
      var selectedCount = visible.filter(function (dish) { return state.dishSelected[dish.id]; }).length;
      html += '<div class="module-toolbar batch-toolbar"><span class="toolbar-count" id="batchCount">已选 ' + selectedCount + ' 项</span>' +
        '<button class="toolbar-secondary" id="batchSelectAll"' + (!state.dishesLoaded ? ' disabled' : '') + '>全选</button>' +
        '<button class="toolbar-secondary" data-batch-status="on"' + (!state.dishesLoaded ? ' disabled' : '') + '>上架</button>' +
        '<button class="toolbar-secondary" data-batch-status="soldout"' + (!state.dishesLoaded ? ' disabled' : '') + '>售罄</button>' +
        '<button class="toolbar-secondary" data-batch-status="off"' + (!state.dishesLoaded ? ' disabled' : '') + '>下架</button>' +
        '<button class="toolbar-secondary danger-chip" id="batchDeleteBtn"' + (!state.dishesLoaded ? ' disabled' : '') + '>删除所选</button>' +
        '<button class="toolbar-secondary" id="batchCancelBtn">取消</button></div>';
    } else {
      html += '<div class="module-toolbar"><span class="toolbar-count">' + (state.dishesLoaded ? '共 ' + visible.length + ' 道菜' : '菜品数量未知') + '</span>' +
      '<button class="toolbar-secondary" id="manageCategories"' + (!state.dishesLoaded ? ' disabled' : '') + '>分类管理</button>' +
      '<button class="toolbar-secondary" id="multiSelectBtn"' + (!state.dishesLoaded ? ' disabled' : '') + '>多选</button>' +
      '<button class="toolbar-primary" id="addDishBtn"' + (!state.dishesLoaded ? ' disabled' : '') + '>+ 新增菜品</button></div>';
    }
    html += '<div class="card dish-filters"><div class="field"><label for="dishSearch">搜索菜品</label><input id="dishSearch" placeholder="输入菜品名称" value="' + esc(state.dishKeyword) + '"></div>' +
      '<div class="field"><label for="dishFilter">分类</label><select id="dishFilter"><option value="">全部分类</option>' +
      state.categories.map(function (category) { return '<option value="' + esc(category.id) + '"' + (state.dishCategory === category.id ? ' selected' : '') + '>' + esc(category.name) + '</option>'; }).join('') +
      '</select></div><button class="btn-line" id="applyDishFilter">搜索</button></div>';
    if (state.dishesLoaded && !visible.length) { html += '<div class="empty">' + emptyIcon() + '<p>没有匹配的菜品</p></div>'; }
    var displayedCategories = state.categories.slice();
    Object.keys(grouped).forEach(function (id) {
      if (!state.categories.some(function (category) { return category.id === id; })) { displayedCategories.push({ id: id, name: '已删除分类' }); }
    });
    displayedCategories.forEach(function (category) {
      var dishes = grouped[category.id] || [];
      if (!dishes.length) { return; }
      html += '<div class="card dish-category"><div class="section-title">' + esc(category.name) +
        ' <span class="muted">' + dishes.length + '</span></div>';
      dishes.forEach(function (dish) {
        var checked = multi && !!state.dishSelected[dish.id];
        html += '<div class="dish-row' + (checked ? ' selected' : '') + '" data-dish="' + dish.id + '">' +
          (multi ? '<label class="dish-check"><input type="checkbox" data-check="' + dish.id + '"' + (checked ? ' checked' : '') + ' aria-label="选择菜品 ' + esc(dish.name) + '"></label>' : '') +
          (dish.image ? '<img class="dish-thumb" src="' + esc(dish.image) + '" alt="" loading="lazy">' : '<span class="dish-thumb dish-placeholder" aria-hidden="true">' + ICONS.dishes + '</span>') +
          '<button class="info" type="button" aria-label="' + (multi ? '选择菜品 ' : '编辑菜品 ') + esc(dish.name) + '"><span class="n">' + esc(dish.name) + '</span>' +
          '<span class="p">¥' + money(dish.price) + ' <span>· 月销 ' + (dish.monthlySales || 0) + '</span></span></button>' +
          '<div class="btns' + (!multi ? ' with-delete' : '') + '">' +
            '<button class="chip ' + (dish.status === 'on' ? 'on' : '') + '" data-set="on" data-id="' + dish.id + '">上架</button>' +
            '<button class="chip ' + (dish.status === 'soldout' ? 'soldout' : '') + '" data-set="soldout" data-id="' + dish.id + '">售罄</button>' +
            '<button class="chip ' + (dish.status === 'off' ? 'off' : '') + '" data-set="off" data-id="' + dish.id + '">下架</button>' +
            (!multi ? '<button class="chip danger-chip" data-del="' + dish.id + '">删除</button>' : '') +
          '</div></div>';
      });
      html += '</div>';
    });
    html += '</div>';
    shell(html);

    var retryDishes = document.getElementById('retryDishes');
    if (retryDishes) { retryDishes.onclick = function () { loadDishes().catch(function () {}); }; }

    Array.prototype.forEach.call($app.querySelectorAll('button[data-set]'), function (button) {
      button.onclick = function () {
        var dishId = button.getAttribute('data-id');
        var status = button.getAttribute('data-set');
        if (state.dishBusy[dishId] || state.dishBatchBusy) { return; }
        state.dishBusy[dishId] = true;
        Array.prototype.forEach.call($app.querySelectorAll('button[data-set]'), function (item) { if (item.getAttribute('data-id') === dishId) { item.disabled = true; } });
        api('/merchant/dishes/' + dishId + '/status', { method: 'PATCH', body: { status: status } })
          .then(function () { toast('已更新'); })
          .catch(function (error) { toast(error.code ? error.message : '操作结果未知，请刷新后确认'); })
          .finally(function () { delete state.dishBusy[dishId]; loadDishes().catch(function () { toast('菜品刷新失败，请重试'); }); });
      };
    });
    // 行内删除（危险操作，强确认）
    Array.prototype.forEach.call($app.querySelectorAll('button[data-del]'), function (button) {
      button.onclick = function () {
        var dishId = button.getAttribute('data-del');
        if (state.dishDeleteBusy[dishId] || state.dishBatchBusy) { return; }
        if (!window.confirm('删除菜品后不可恢复，确认？')) { return; }
        state.dishDeleteBusy[dishId] = true;
        button.disabled = true;
        api('/merchant/dishes/' + dishId, { method: 'DELETE' })
          .then(function () { toast('已删除'); return loadDishes(); })
          .catch(function (error) { toast(error.code ? error.message : '删除结果未知，请刷新后确认'); })
          .finally(function () { delete state.dishDeleteBusy[dishId]; button.disabled = false; });
      };
    });
    Array.prototype.forEach.call($app.querySelectorAll('input[data-check]'), function (input) {
      input.onchange = function () { setDishSelected(input.getAttribute('data-check'), input.checked); };
    });
    if (multi) {
      var selectAllBtn = document.getElementById('batchSelectAll');
      if (selectAllBtn) {
        selectAllBtn.onclick = function () {
          // 全选只作用于当前筛选结果
          visibleDishes().forEach(function (dish) { state.dishSelected[dish.id] = true; });
          renderDishes();
        };
      }
      Array.prototype.forEach.call($app.querySelectorAll('button[data-batch-status]'), function (button) {
        button.onclick = function () { submitBatchStatus(button.getAttribute('data-batch-status'), button.textContent); };
      });
      var batchDeleteBtn = document.getElementById('batchDeleteBtn');
      if (batchDeleteBtn) { batchDeleteBtn.onclick = submitBatchDelete; }
      var batchCancelBtn = document.getElementById('batchCancelBtn');
      if (batchCancelBtn) {
        batchCancelBtn.onclick = function () { state.dishMultiSelect = false; state.dishSelected = {}; renderDishes(); };
      }
    } else {
      var multiSelectBtn = document.getElementById('multiSelectBtn');
      if (multiSelectBtn) {
        multiSelectBtn.onclick = function () { state.dishMultiSelect = true; state.dishSelected = {}; renderDishes(); };
      }
    }
    var addDishBtn = document.getElementById('addDishBtn');
    if (addDishBtn) { addDishBtn.onclick = function () { openDishForm(); }; }
    var manage = document.getElementById('manageCategories');
    if (manage) { manage.onclick = openCategoryManager; }
    document.getElementById('applyDishFilter').onclick = function () {
      var keyword = document.getElementById('dishSearch').value.trim();
      var category = document.getElementById('dishFilter').value;
      // 多选模式下切换筛选即清空已选，避免误删当前不可见的菜品
      if (state.dishMultiSelect && (keyword !== state.dishKeyword || category !== state.dishCategory)) {
        state.dishSelected = {};
      }
      state.dishKeyword = keyword;
      state.dishCategory = category;
      renderDishes();
    };
    Array.prototype.forEach.call($app.querySelectorAll('.dish-row .info'), function (node) {
      node.onclick = function () {
        var id = node.parentNode.getAttribute('data-dish');
        if (state.dishMultiSelect) {
          // 多选模式下点击行切换勾选，不再打开编辑表单
          setDishSelected(id, !state.dishSelected[id]);
          return;
        }
        var dish = state.dishes.filter(function (item) { return item.id === id; })[0];
        if (dish) { openDishForm(dish); }
      };
    });
  }

  function openCategoryManager() {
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
      '<div class="field"><label>描述</label><textarea id="dishDesc">' + esc(editing ? dish.description : '') + '</textarea></div>' +
      '<section class="field" aria-label="菜品规格"><h4>菜品规格（可选）</h4><div id="specEditor"></div></section>' +
      '<div class="field"><label>图片（可选，JPEG/PNG/WebP/GIF）</label><div id="dishImageArea" class="dish-image-area"></div></div>' +
      '<button class="btn-block" id="saveDish">保存</button>' +
      (editing ? '<button class="btn-line danger-text" id="deleteDish" style="margin-top:8px">删除菜品</button>' : '');
    var sheet = openSheet(html);
    var imageUrl = editing ? dish.image : '';
    var collectSpecs = mountSpecEditor(sheet, dish);
    var uploading = false, uploadGeneration = 0, saving = false;
    var imageArea = sheet.querySelector('#dishImageArea');

    // 已录图片直接显示缩略图（与列表 dish-thumb 同规则），按钮按有无图片切换为更改/选择
    function drawImageField() {
      var uploadLabel = '<label class="dish-upload" for="dishImage">' + (imageUrl ? '更改图片' : '选择图片') +
        '<input id="dishImage" type="file" accept="image/jpeg,image/png,image/webp,image/gif"></label>';
      if (imageUrl) {
        imageArea.innerHTML = '<img class="dish-form-thumb" src="' + esc(imageUrl) + '" alt="当前菜品图片">' + uploadLabel;
        var img = imageArea.querySelector('.dish-form-thumb');
        // 图地址加载失败时不显示裂图，退回占位框；imageUrl 保持不变，保存仍保留原路径
        img.onerror = function () {
          var placeholder = document.createElement('span');
          placeholder.className = 'dish-form-thumb dish-form-thumb-empty';
          placeholder.setAttribute('aria-hidden', 'true');
          placeholder.innerHTML = ICONS.dishes;
          img.replaceWith(placeholder);
        };
      } else {
        imageArea.innerHTML = '<span class="dish-form-thumb dish-form-thumb-empty" aria-hidden="true">' + ICONS.dishes + '</span>' + uploadLabel;
      }
      imageArea.querySelector('#dishImage').onchange = onImagePicked;
    }

    function onImagePicked(event) {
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
          // 存相对路径（F-M013）：顾客端同源加载，换部署地址后仍可达；绝对 url 只随上传时的访问地址有效
          if (payload.code === 0) { imageUrl = payload.data.path; drawImageField(); toast('图片已上传'); }
          else { toast(payload.message); }
        }).catch(function () { if (generation === uploadGeneration) { toast('上传失败，请重试'); } })
        .finally(function () { if (generation === uploadGeneration) { uploading = false; } });
    }

    drawImageField();

    sheet.querySelector('#saveDish').onclick = function () {
      var name = (sheet.querySelector('#dishName').value || '').trim();
      var priceText = sheet.querySelector('#dishPrice').value.trim();
      var categoryId = sheet.querySelector('#dishCategory').value;
      var description = sheet.querySelector('#dishDesc').value || '';
      if (saving) { return; }
      if (uploading) { toast('图片上传中，请稍候'); return; }
      if (!name || name.length > 60) { toast('菜品名称须为 1 至 60 个字'); return; }
      if (!categoryId) { toast('请选择分类'); return; }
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
  function tableIllustration(table) {
    var seats = Math.max(1, Math.min(Number(table.seats) || 4, 50));
    var drawn = Math.min(seats, 10);
    var occupied = table.status === 'dining' && Number.isInteger(table.currentDiners) ? table.currentDiners : 0;
    var chairs = '';
    for (var i = 0; i < drawn; i++) {
      chairs += '<span class="table-chair' + (i < occupied ? ' occupied' : '') + '" style="--angle:' + (i * 360 / drawn) + 'deg"></span>';
    }
    return '<div class="table-illustration" aria-hidden="true">' + chairs + '<span class="table-top"></span></div>' +
      (seats > drawn ? '<span class="table-diagram-note">座位示意</span>' : '');
  }

  function renderTables() {
    var diningCount = state.tables.filter(function (table) { return table.status === 'dining'; }).length;
    var html = '<div class="page tables-page">' +
      (state.tablesError ? '<div class="card" role="alert">' + esc(state.tablesError) + ' <button class="chip" id="retryTables">重试</button></div>' : '') +
      (!state.tablesLoaded && !state.tablesError ? '<div class="empty" role="status">正在加载桌台…</div>' : '') +
      '<div class="table-overview"><div class="table-summary" aria-label="桌台概览">' +
      '<div><span>空闲<small>（含停用）</small></span><strong>' + (state.tables.length - diningCount) + '<small> 张</small></strong></div>' +
      '<div><span>就餐中</span><strong>' + diningCount + '<small> 张</small></strong></div>' +
      '<div><span>总桌台</span><strong>' + state.tables.length + '<small> 张</small></strong></div></div>' +
      '<button class="table-add" id="addTableBtn">+ 新增桌台</button>' +
      '</div><div class="table-grid">';
    state.tables.forEach(function (table) {
      var id = esc(table.id);
      var disabled = state.tableBusy[table.id] ? ' disabled' : '';
      var dining = table.status === 'dining';
      var diners = dining && Number.isInteger(table.currentDiners) ? table.currentDiners : null;
      // F-M014：操作区首位主按钮「结算」——仅就餐中且启用且有活跃会话的桌台可点，
      // 空闲/停用/无活跃会话置灰（沿释放/删除按钮的禁用模式）。
      var canSettle = dining && !!table.enabled && !!table.hasActiveSession;
      html += '<div class="table-card ' + (dining ? 'is-dining' : 'is-free') + '"><div class="table-card-head"><div class="n">' + esc(table.name) + '</div>' +
        '<span class="table-status ' + (table.enabled ? (dining ? 'dining' : 'free') : 'disabled') + '">' + (table.enabled ? (dining ? '就餐中' : '空闲') : '已停用') + '</span></div>' +
        '<div class="table-card-body"><div class="table-visual">' + tableIllustration(table) + '</div><div class="table-details">' +
        (diners === null ? '<div class="table-no-diners">暂无人数</div>' : '<div class="table-diners">下单人数 ' + diners + ' 人</div>') +
        '<div class="table-seats">座位数 ' + esc(table.seats) + '</div>' +
        '<div class="table-meta ' + (dining ? 'dining' : 'free') + '">未完结 ' + (table.openOrderCount || 0) + ' 单</div></div></div>' +
        '<div class="table-enabled">' + (table.enabled ? '已启用' : '已停用') + '</div>' +
        '<div class="acts"><button class="primary" data-settle="' + id + '"' + (canSettle && !state.tableBusy[table.id] ? '' : ' disabled') + '>结算</button>' +
        '<button class="qr" data-qr="' + id + '">二维码</button>' +
        '<button data-release="' + id + '"' + disabled + '>释放</button>' +
        '<button data-edit-table="' + id + '">编辑</button>' +
        '<button class="danger" data-del-table="' + id + '"' + disabled + '>删除</button></div></div>';
    });
    html += '</div>' + (state.tablesLoaded && !state.tables.length ? '<div class="empty"><p>暂无桌台</p></div>' : '') +
      '<p class="muted" style="margin-top:12px">点「二维码」可查看并保存桌台码；顾客扫码即进入点餐页。</p></div>';
    shell(html);

    var retryTables = document.getElementById('retryTables');
    if (retryTables) { retryTables.onclick = function () { loadTables().catch(function () {}); }; }

    Array.prototype.forEach.call($app.querySelectorAll('button[data-settle]'), function (button) {
      button.onclick = function () {
        if (button.disabled || state.tableBusy[button.getAttribute('data-settle')]) { return; }
        openTableCheckout(button.getAttribute('data-settle'));
      };
    });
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
    Array.prototype.forEach.call($app.querySelectorAll('button[data-del-table]'), function (button) {
      button.onclick = function () {
        var id = button.getAttribute('data-del-table');
        var table = state.tables.filter(function (item) { return item.id === id; })[0];
        if (!table || state.tableBusy[id]) { return; }
        var hint = '删除后不可恢复，顾客扫码将提示桌台码无效，历史订单仍会保留。';
        if (table.openOrderCount > 0) { hint += '当前有 ' + table.openOrderCount + ' 个未完结订单。'; }
        if (!window.confirm(hint + '确认删除「' + table.name + '」？')) { return; }
        state.tableBusy[id] = true;
        button.disabled = true;
        api('/merchant/tables/' + encodeURIComponent(id), { method: 'DELETE' })
          .then(function () { toast('桌台已删除'); })
          .catch(function (error) { toast(error.code ? error.message : '删除结果未知，请刷新桌台确认'); })
          .finally(function () { delete state.tableBusy[id]; loadTables().catch(function () { toast('刷新失败，请重试'); }); });
      };
    });
    var addBtn = document.getElementById('addTableBtn');
    if (addBtn) { addBtn.onclick = function () { openTableForm(); }; }
  }

  function openQrSheet(tableId) {
    api('/merchant/tables/' + tableId + '/qrcode').then(function (data) {
      var localAddress = false;
      try {
        var host = new URL(data.url).hostname.toLowerCase();
        localAddress = host === 'localhost' || host === '0.0.0.0' || host === '::1' || host === '[::1]' || /^127\./.test(host);
      } catch (error) { localAddress = true; }
      var html = '<h3>' + esc(data.tableName) + ' · 桌台码</h3>' +
        (localAddress ? '<p role="alert">当前二维码指向本机地址，其他手机可能无法访问。请使用手机可访问的服务地址重新打开工作台。</p>' : '') +
        '<div class="qr-box" id="qrBox">' + data.svg + '</div>' +
        '<button class="btn-line" id="regenerateQr">更换桌台码</button>' +
        '<div class="field" style="margin-top:10px"><a class="btn-line qr-download" id="savePng">下载二维码 PNG（可打印 / 存相册）</a></div>' +
        '<div class="field"><button class="btn-line" id="openUrl">在新窗口打开点餐页</button></div>';
      var sheet = openSheet(html);
      var current = { url: data.url, base: data.baseUsed, code: data.tableCode };
      var pngGeneration = 0;
      var pngObjectUrl = null;
      var pngBlob = null;
      var bridgeSave = window.SomniaApp && typeof window.SomniaApp.saveBase64 === 'function';

      function pngFilename() { return 'table-' + current.code + '.png'; }

      // 商家 App 的 WebView 不处理 <a download>/blob 链接（点击静默无效）：
      // 有原生桥（window.SomniaApp）时交给原生写入系统「下载」，否则维持浏览器下载行为。
      function savePngFile() {
        var png = sheet.querySelector('#savePng');
        var filename = pngFilename();
        if (bridgeSave) {
          if (!pngBlob) { toast('二维码还在准备中，请稍候再试'); return; }
          var reader = new FileReader();
          reader.onload = function () {
            try { window.SomniaApp.saveBase64(String(reader.result), filename); }
            catch (error) { toast('保存失败，请重试'); }
          };
          reader.onerror = function () { toast('二维码下载暂不可用'); };
          reader.readAsDataURL(pngBlob);
          return;
        }
        if (!pngBlob) { return; }
        if (pngObjectUrl) { URL.revokeObjectURL(pngObjectUrl); pngObjectUrl = null; }
        pngObjectUrl = URL.createObjectURL(pngBlob);
        png.setAttribute('href', pngObjectUrl);
        png.setAttribute('download', filename);
      }

      function refreshPng() {
        var png = sheet.querySelector('#savePng');
        var generation = ++pngGeneration;
        pngBlob = null;
        png.removeAttribute('href');
        if (pngObjectUrl) { URL.revokeObjectURL(pngObjectUrl); pngObjectUrl = null; }
        api('/auth/merchant/me').then(function () {
          return fetch(API + '/merchant/tables/' + encodeURIComponent(tableId) + '/qrcode.png?scale=12&base=' + encodeURIComponent(current.base), {headers: {Authorization: 'Bearer ' + state.token}});
        })
          .then(function (response) { if (!response.ok) { throw new Error('下载失败'); } return response.blob(); })
          .then(function (blob) {
            if (sheet === sheetNode && generation === pngGeneration) {
              pngBlob = blob;
              if (!bridgeSave) { savePngFile(); }
            }
          }).catch(function () { toast('二维码下载暂不可用'); });
        png.setAttribute('download', pngFilename());
      }
      refreshPng();
      sheet.querySelector('#savePng').addEventListener('click', function (event) {
        if (bridgeSave) { event.preventDefault(); savePngFile(); }
      });

      sheet.querySelector('#regenerateQr').onclick = function () {
        if (!window.confirm('更换后旧二维码立即失效，已打印的二维码也不能再使用。确认更换？')) { return; }
        var button = this;
        button.disabled = true;
        pngGeneration++;
        if (pngObjectUrl) { URL.revokeObjectURL(pngObjectUrl); pngObjectUrl = null; }
        current.url = '';
        sheet.querySelector('#savePng').removeAttribute('href');
        sheet.querySelector('#qrBox').textContent = '正在更换桌台码…';
        api('/merchant/tables/' + encodeURIComponent(tableId) + '/qrcode/regenerate', { method: 'POST' })
          .then(function () {
            // The old code is already invalid, even if loading the replacement fails.
            current.url = '';
            sheet.querySelector('#savePng').removeAttribute('href');
            sheet.querySelector('#qrBox').textContent = '正在获取新二维码…';
            return api('/merchant/tables/' + encodeURIComponent(tableId) + '/qrcode?base=' + encodeURIComponent(current.base));
          }).then(function (fresh) {
            current.url = fresh.url; current.base = fresh.baseUsed; current.code = fresh.tableCode;
            sheet.querySelector('#qrBox').innerHTML = fresh.svg;
            refreshPng();
            toast('桌台码已更换，请保存并重新打印');
            return loadTables();
          }).catch(function (error) {
            sheet.querySelector('#qrBox').textContent = '请关闭后重新查看二维码';
            toast((error.message || '操作结果未知') + '，请关闭后重新查看二维码');
          }).finally(function () { button.disabled = false; });
      };

      sheet.querySelector('#openUrl').onclick = function () {
        if (!current.url) { return; }
        if (window.SomniaApp && typeof window.SomniaApp.openExternal === 'function') {
          // 商家 App：交给系统浏览器新开，避免 WebView 把工作台页面替换掉
          window.SomniaApp.openExternal(current.url);
          return;
        }
        window.open(current.url, '_blank');
      };
    }).catch(function (error) { toast(error.message); });
  }

  function openTableForm(table) {
    var editing = !!table;
    var html = '<h3>' + (editing ? '编辑桌台' : '新增桌台') + '</h3>' +
      '<div class="field"><label for="tableName">桌号 *</label><input id="tableName" maxlength="30" value="' + esc(editing ? table.name : '') + '" placeholder="如 9号桌"></div>' +
      '<div class="field"><label for="tableSeats">座位数</label><input id="tableSeats" type="number" value="' + (editing ? table.seats : 4) + '" min="1" max="50" step="1"></div>' +
      (editing ? '<div class="field"><label><input id="tableEnabled" type="checkbox" style="width:auto"' + (table.enabled ? ' checked' : '') + '> 启用桌台</label></div>' : '') +
      '<button class="btn-block" id="saveTable">保存</button>' +
      (editing ? '<button class="btn-line danger-text" id="deleteTable" style="margin-top:8px">删除桌台</button>' : '');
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
    var del = sheet.querySelector('#deleteTable');
    if (del) {
      del.onclick = function () {
        if (!window.confirm('删除后不可恢复，顾客扫码将提示桌台码无效，历史订单仍会保留。当前有 ' + (table.openOrderCount || 0) + ' 个未完结订单。确认删除「' + table.name + '」？')) { return; }
        del.disabled = true;
        api('/merchant/tables/' + encodeURIComponent(table.id), { method: 'DELETE' })
          .then(function () { if (sheet === sheetNode) { closeSheet(); } toast('桌台已删除'); return loadTables(); })
          .catch(function (error) { toast(error.code ? error.message : '删除结果未知，请刷新桌台确认'); })
          .finally(function () { del.disabled = false; });
      };
    }
  }

  /* ---------------- 服务呼叫 ---------------- */
  var listenerLocal = null, listenerServer = null, listenerAuthorization = null, listenerAuthorizing = false;
  function nativeListenerCommand(action) {
    window.location.href = 'somnia://listener-' + action;
  }
  function updateVmqIndicator() {
    var indicator = document.getElementById('vmqIndicator');
    if (!indicator) { return; }
    var isTester = state.user && state.user.isTester;
    var isApp = /SomniaStationApp\//.test(navigator.userAgent);
    // 开关位置跟随本机监听的实际启用状态（点下去做什么就显示什么）；
    // 「监听已开启」仅在服务端整体在线时显示（F-M012），本机已开启但服务端异常时单独可见（ADR-0004）。
    var switchOn = !!state.vmqLocalUp;
    var label = state.vmqStatus === 'checking' ? '监听检查中'
      : state.vmqStatus === 'online' ? '监听已开启'
      : switchOn ? '本机已开启 · 服务不可用'
      : '监听未开启';
    indicator.className = 'vmq-indicator vmq-' + state.vmqStatus;
    indicator.innerHTML = '<span class="vmq-dot" aria-hidden="true"></span>' + esc(label);
    indicator.setAttribute('aria-checked', switchOn ? 'true' : 'false');
    indicator.setAttribute('aria-label', label + (state.vmqMessage ? '，' + state.vmqMessage : ''));
    indicator.title = state.vmqMessage || label;
    // 不用原生 disabled：禁用时仍保留可点击，点击后弹提示说明原因，避免"点了没反应"。
    var blocked = !!isTester || !isApp || !state.user || listenerAuthorizing;
    if (blocked) { indicator.setAttribute('aria-disabled', 'true'); } else { indicator.removeAttribute('aria-disabled'); }
    var message = document.getElementById('listenerHint');
    if (message) { message.textContent = isTester ? '测试环境不支持真实收款监听。' : (!isApp ? '请在 Android 商家 App 中开启本机监听。' : state.vmqMessage); }
  }
  function evaluateListenerStatus() {
    if (!listenerLocal || !listenerServer) return;
    var reasons = {unpaired: '本机尚未授权，请开启监听。', offline: '设备离线或心跳已过期，请检查网络和后台运行。',
      vmq_unavailable: 'Vmq 未连接，请检查服务配置。', review: '存在待核对线索，请先核对。', test_store: '测试环境不支持真实收款监听。'};
    state.vmqStatus = 'offline';
    // 开关位置=本机监听启用且系统监听在连；review/授权失效/服务端异常在提示中分别可见
    state.vmqLocalUp = !!(listenerLocal.enabled && listenerLocal.permission && listenerLocal.connected);
    if (listenerLocal.review) state.vmqMessage = '本机上传已暂停。请在设置页核对并恢复。';
    else if (!listenerLocal.enabled) state.vmqMessage = '本机监听未开启。';
    else if (!listenerLocal.permission) state.vmqMessage = '通知读取权限未开启，请在系统设置中授权。';
    else if (!listenerLocal.connected) state.vmqMessage = '系统监听未连接，请检查后台运行限制。';
    else if (!listenerLocal.deviceId || listenerLocal.deviceId !== listenerServer.deviceId) state.vmqMessage = '本机授权已失效，请关闭后重新开启。';
    else if (listenerServer.state !== 'online') state.vmqMessage = reasons[listenerServer.state] || '监听状态不可用。';
    else { state.vmqStatus = 'online'; state.vmqMessage = ''; }
    updateVmqIndicator();
  }
  window.somniaListenerNative = function (local) {
    listenerLocal = local; evaluateListenerStatus();
  };
  window.somniaListenerAuthorize = function () {
    if (listenerAuthorizing || !state.user || state.user.isTester || window.location.protocol !== 'https:') return;
    listenerAuthorizing = true; updateVmqIndicator();
    api('/merchant/payment-listener/authorize', {method: 'POST'}).then(function (data) {
      listenerAuthorization = data; nativeListenerCommand('commit');
      window.setTimeout(function () {
        if (listenerAuthorization === data) { listenerAuthorization = null; listenerAuthorizing = false; state.vmqStatus = 'offline'; state.vmqMessage = '保存设备授权失败，请重试。'; updateVmqIndicator(); }
      }, 8000);
    }).catch(function (error) { listenerAuthorizing = false; state.vmqStatus = 'offline'; state.vmqMessage = error.message || '授权失败，请重试。'; updateVmqIndicator(); });
  };
  window.somniaTakeListenerAuthorization = function () {
    var result = listenerAuthorization; listenerAuthorization = null; listenerAuthorizing = false; updateVmqIndicator(); return result;
  };
  function toggleListener() {
    if (!state.user || state.user.isTester) { toast('测试环境不支持真实收款监听。'); return; }
    if (!/SomniaStationApp\//.test(navigator.userAgent)) { toast('请在 Android 商家 App 中开启本机监听。'); return; }
    if (listenerAuthorizing) { toast('正在授权本机监听，请稍候。'); return; }
    if (window.location.protocol !== 'https:') { state.vmqMessage = '请使用可信 HTTPS 地址连接商家 App。'; updateVmqIndicator(); toast(state.vmqMessage); return; }
    if (!listenerLocal) { loadVmqStatus(); return; }
    if (state.vmqLocalUp) { nativeListenerCommand('disable'); }
    else { nativeListenerCommand('enable'); }
    window.setTimeout(loadVmqStatus, 1000);
  }
  function loadVmqStatus() {
    if (state.user && state.user.isTester) { state.vmqStatus = 'offline'; state.vmqLocalUp = false; state.vmqMessage = '测试环境不支持真实收款监听。'; updateVmqIndicator(); return; }
    if (!/SomniaStationApp\//.test(navigator.userAgent) || window.location.protocol !== 'https:') {
      state.vmqStatus = 'offline'; state.vmqLocalUp = false; state.vmqMessage = window.location.protocol !== 'https:' ? '请使用可信 HTTPS 地址连接商家 App。' : '请在 Android 商家 App 中开启本机监听。'; updateVmqIndicator(); return;
    }
    if (state.vmqLoading) return;
    state.vmqLoading = true; state.vmqStatus = 'checking'; state.vmqLocalUp = false; listenerLocal = null; listenerServer = null; updateVmqIndicator();
    nativeListenerCommand('status');
    api('/merchant/payment-listener/status').then(function (data) { listenerServer = data; evaluateListenerStatus(); })
      .catch(function () { state.vmqStatus = 'offline'; state.vmqMessage = '后端不可达，请检查网络。'; updateVmqIndicator(); })
      .finally(function () { state.vmqLoading = false; state.vmqCheckedAt = Date.now(); });
    window.setTimeout(function () { if (!listenerLocal && state.vmqStatus === 'checking') { state.vmqStatus = 'offline'; state.vmqMessage = '无法读取本机监听状态，请更新或重启 App。'; updateVmqIndicator(); } }, 3000);
  }

  function renderCalls() {
    var html = '<div class="page calls-page"><p id="listenerHint" class="muted" role="status"></p><div class="calls-toolbar"><div class="seg" id="callSeg">' +
      '<button data-call-tab="pending" aria-pressed="' + (state.callTab === 'pending') + '" class="' + (state.callTab === 'pending' ? 'active' : '') + '">未处理</button>' +
      '<button data-call-tab="resolved" aria-pressed="' + (state.callTab === 'resolved') + '" class="' + (state.callTab === 'resolved' ? 'active' : '') + '">已处理</button></div>' +
      '<button class="chip calls-refresh" id="refreshCalls"' + (state.callLoading ? ' disabled' : '') + '><span aria-hidden="true">↻</span> 刷新呼叫</button></div>';
    if (state.callError) {
      html += '<div class="card" role="alert">' + esc(state.callError) + (state.callLoaded ? '；下方为上次结果' : '') +
        ' <button class="chip" id="retryCalls">重试</button></div>';
    }
    if (state.callActionError) { html += '<div class="card" role="alert">' + esc(state.callActionError) + '</div>'; }
    if (!state.callLoaded && !state.callError) { html += '<div class="empty" role="status">正在加载呼叫…</div>'; }
    else if (state.callLoaded && !state.calls.length) { html += '<div class="empty">' + emptyIcon(ICONS.calls) + '<p>暂无' + (state.callTab === 'pending' ? '未处理' : '已处理') + '呼叫</p></div>'; }
    var kinds = { service: '呼叫服务', bill: '请求结账', water: '请求加水' };
    state.calls.forEach(function (call) {
      html += '<div class="card call-card"><div class="call-summary"><span class="call-icon" aria-hidden="true">' + (call.kind === 'bill' ? ICONS.orders : ICONS.calls) + '</span>' +
        '<div class="call-identity"><span class="table">' + esc(call.table ? call.table.name : '未知桌台') + '</span>' +
        '<span class="call-kind">' + esc(kinds[call.kind] || call.kind) + '</span></div>' +
        '<div class="call-meta"><span class="when">' + esc(timeText(call.createdAt)) + '</span>' +
        '<span class="tag ' + (call.status === 'pending' ? 'call-pending' : 'call-resolved') + '">' + (call.status === 'pending' ? '未处理' : '已处理') + '</span></div></div>' +
        (call.note ? '<div class="note">备注：' + esc(call.note) + '</div>' : '') +
        (call.status === 'pending' ? '<div class="ops">' +
          (call.kind === 'bill' && call.checkoutRequired ? '<button class="primary" data-checkout-call="' + esc(call.id) + '">查看结账</button>' :
            '<button class="primary" data-resolve-call="' + esc(call.id) + '"' + (state.callBusy[call.id] ? ' disabled' : '') + '>标记已处理</button>') + '</div>' : '') + '</div>';
    });
    html += '<p class="muted">列表最多显示最近 100 条呼叫。</p></div>';
    shell(html);
    updateVmqIndicator();
    document.getElementById('callSeg').onclick = function (event) {
      var button = event.target.closest('[data-call-tab]');
      if (!button || button.getAttribute('data-call-tab') === state.callTab) { return; }
      state.callTab = button.getAttribute('data-call-tab'); state.calls = []; state.callLoaded = false; state.callError = '';
      loadCalls();
    };
    document.getElementById('refreshCalls').onclick = function () { loadCalls(); loadVmqStatus(); };
    var retry = document.getElementById('retryCalls');
    if (retry) { retry.onclick = loadCalls; }
    Array.prototype.forEach.call($app.querySelectorAll('[data-checkout-call]'), function (button) {
      button.onclick = function () { openCallCheckout(button.getAttribute('data-checkout-call')); };
    });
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
  function statsDateFields(id, label, value) {
    var parts = (value || '').split('-');
    var year = Number(parts[0]) || new Date().getFullYear();
    function options(start, end, selected, suffix) {
      var html = '';
      for (var n = start; n <= end; n++) {
        var v = String(n).padStart(2, '0');
        html += '<option value="' + v + '"' + (n === Number(selected) ? ' selected' : '') + '>' + n + suffix + '</option>';
      }
      return html;
    }
    return '<div class="field"><span class="stats-date-label">' + label + '</span><div class="stats-date">' +
      '<select id="' + id + 'Year" aria-label="' + label + '年">' + options(Math.min(1900, year), Math.max(2100, year), year, '年') + '</select>' +
      '<select id="' + id + 'Month" aria-label="' + label + '月">' + options(1, 12, parts[1], '月') + '</select>' +
      '<select id="' + id + 'Day" aria-label="' + label + '日">' + options(1, 31, parts[2], '日') + '</select></div></div>';
  }

  function statsDateValue(id) {
    var year = document.getElementById(id + 'Year').value;
    var month = document.getElementById(id + 'Month').value;
    var day = document.getElementById(id + 'Day').value;
    var date = new Date(Number(year), Number(month) - 1, Number(day));
    if (date.getFullYear() !== Number(year) || date.getMonth() !== Number(month) - 1 || date.getDate() !== Number(day)) { return ''; }
    return year + '-' + month + '-' + day;
  }

  function statsDateText(value, short) {
    var parts = value.split('-');
    return (short ? '' : parts[0] + '年') + Number(parts[1]) + '月' + Number(parts[2]) + '日';
  }

  function renderStats() {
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
    html += '<div class="card"><h3>营收及订单趋势</h3>' + statsDateFields('statsFrom', '开始日期', state.statsFrom) +
      statsDateFields('statsTo', '结束日期', state.statsTo) +
      '<button class="btn-line" id="queryStats"' + (state.statsLoading ? ' disabled' : '') + '>' + (state.statsLoading ? '查询中…' : '查询') + '</button>' +
      '<p class="muted">当前结果：' + esc(statsDateText(state.revenue.from)) + ' 至 ' + esc(statsDateText(state.revenue.to)) + '</p>' +
      (series.length ? series.map(function (item) {
        return '<div class="bar-row"><span class="name">' + esc(statsDateText(item.date, true)) + '</span>' +
          '<span class="bar"><i style="width:' + Math.round(item.revenue / max * 100) + '%"></i></span>' +
          '<span>¥' + money(item.revenue) + ' · ' + item.orderCount + ' 单</span></div>';
      }).join('') : '<p class="muted">该日期范围暂无订单</p>') + '</div>';
    html += '<p class="muted">口径：' + esc((s.caliber || '') ) + '；客单价为营收除以计入营收订单数；订单数包含取消单；菜品销量统计未取消订单。概览与趋势按订单创建时间及门店时区切日。</p></div>';
    shell(html);
    var retryStats = document.getElementById('retryStats');
    if (retryStats) { retryStats.onclick = loadStats; }
    document.getElementById('queryStats').onclick = function () {
      var from = statsDateValue('statsFrom'), to = statsDateValue('statsTo');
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

  function replaceSheet(sheet, content) {
    if (sheet !== sheetNode) { return false; }
    sheet.innerHTML = '<button type="button" class="sheet-close" aria-label="关闭面板" data-sheet-close>' + ICONS.close + '</button>' + content;
    var title = sheet.querySelector('h3');
    if (title) { title.id = 'checkout-sheet-title'; sheet.setAttribute('aria-labelledby', title.id); }
    sheet.querySelector('[data-sheet-close]').onclick = closeSheet;
    return true;
  }

  /* ---------------- 结算抽屉（呼叫页与桌台页共用渲染，F-M014） ----------------
   * ctx 区分入口：callId=呼叫页结账；tableId=桌台直发（两者共用监听检查）。
   * 变更 014：所有入口的等待态统一优先展示商家上传的静态收款码图片，留存图片
   * 不可用时回退展示结算单收款码；超时结算单由后端在读取时自动核对远端支付单，
   * 解锁后重新点「结算」即可再次发起收款。
   * 等待付款时提供「确认到账」与「刷新状态」两个按钮；收款监听
   * （自动拉起与自动到账确认）保留不变，监听在线时服务端确认后经 checkout.paid
   * 事件把已打开的抽屉刷新为成功态。 */
  function openCallCheckout(callId) {
    var sheet = openSheet('<h3>桌台结账</h3><p role="status">正在获取结算信息…</p>');
    openCheckoutEngine(sheet, {
      callId: callId,
      preview: function () { return api('/merchant/service-calls/' + encodeURIComponent(callId) + '/checkout'); },
      start: function (channel) { return api('/merchant/service-calls/' + encodeURIComponent(callId) + '/checkout', { method: 'POST', body: { channel: channel } }); },
      onPaid: function () { reconcileCalls().catch(function () {}); if (state.view === 'calls') { loadCalls(); } }
    });
  }

  /* backend-0003：顾客呼叫结算后自动弹出结算抽屉（仅预览态：桌号、订单明细、应收合计、
   * 渠道选择与「发起收款」，不自动创建支付单，收款安全口径不变）。每个呼叫只自动弹一次；
   * 已有抽屉打开时不打断当前操作，该呼叫留待下一轮轮询、抽屉关闭后再弹。 */
  function autoOpenCallCheckout(callId) {
    if (!callId || state.autoOpenedCalls[callId] || sheetNode || !state.user) { return; }
    state.autoOpenedCalls[callId] = true;
    openCallCheckout(callId);
  }

  function openTableCheckout(tableId) {
    var sheet = openSheet('<h3>桌台结算</h3><p role="status">正在获取结算信息…</p>');
    openCheckoutEngine(sheet, {
      tableId: tableId,
      preview: function () { return api('/merchant/tables/' + encodeURIComponent(tableId) + '/checkout'); },
      start: function (channel) { return api('/merchant/tables/' + encodeURIComponent(tableId) + '/checkout', { method: 'POST', body: { channel: channel } }); },
      onPaid: function () {
        loadTables().catch(function () {});
        if (state.view === 'orders') { refreshOrders().then(renderCurrentOrders).catch(function () {}); }
        if (state.view === 'calls') { reconcileCalls().catch(function () {}); loadCalls(); }
      }
    });
  }

  /* F-M014：打开桌台结算抽屉时检查收款通知监听；离线时经 somnia://listener-start 深链
   * 自动拉起（与呼叫页开关同机制），失败仅在页面提示、不阻塞收款码展示。 */
  function prepareCheckoutListener(sheet) {
    state.checkoutListenerNote = '';
    if (!state.user) { return; }
    if (state.user.isTester) { state.checkoutListenerNote = '测试环境不支持真实收款和监听。'; return; }
    loadVmqStatus();
    window.setTimeout(function () {
      if (sheet !== sheetNode || !state.user || state.user.isTester) { return; }
      if (state.vmqStatus === 'online') { state.checkoutListenerNote = ''; return; }
      var isApp = /SomniaStationApp\//.test(navigator.userAgent);
      if (isApp && window.location.protocol === 'https:' && !listenerAuthorizing) {
        nativeListenerCommand('start');
        state.checkoutListenerNote = '监听未开启，已自动尝试开启本机监听，请按手机提示完成授权；未开启时收款无法自动确认。';
      } else {
        state.checkoutListenerNote = state.vmqMessage || '收款监听未开启，请在 Android 商家 App 中开启本机监听。';
      }
      var note = sheet.querySelector('[data-listener-note]');
      if (note) { note.textContent = state.checkoutListenerNote; note.hidden = false; }
    }, 1500);
  }

  function openCheckoutEngine(sheet, ctx) {
    prepareCheckoutListener(sheet);
    function listenerNote() {
      return '<p data-listener-note class="muted" role="status"' + (state.checkoutListenerNote ? '' : ' hidden') + '>' +
        esc(state.checkoutListenerNote) + '</p>';
    }
    function showError(error) {
      if (replaceSheet(sheet, '<h3>桌台结账</h3><p role="alert">' + esc(error.message || '连接失败，请刷新重试') + '</p><button class="btn-line" id="checkoutRetry">重试</button>')) {
        sheet.querySelector('#checkoutRetry').onclick = function () { load(); };
      }
    }
    function showCheckout(item) {
      var status = { creating: '正在创建收款单', waiting: '等待付款确认', review: '待商家核对', paid: '结算成功', closed: '结算已关闭' };
      var body = '<h3>' + esc(item.tableName || '桌台') + '结账</h3><p>应收 <strong>¥' + money(item.totalCents) + '</strong> · ' + (item.channel === 1 ? '微信' : '支付宝') + '</p>' +
        listenerNote() +
        '<p role="status">' + esc(status[item.state] || item.state) + '</p>';
      if (item.state === 'waiting') {
        // 变更 014：所有结算入口统一展示商家上传的静态收款码图片（所见即商家自己的码，
        // 顾客须手输金额）；留存图片不可用时回退展示结算单收款码。
        body += '<div class="qr-box" id="checkoutQr" aria-label="顾客付款二维码">正在加载收款码…</div>' +
          '<p role="alert"><strong>请提醒顾客准确输入 ¥' + money(item.totalCents) + '，金额必须一致。</strong></p>' +
          '<p class="muted">顾客支付到账后请点「确认到账」；监听在线时服务端确认到账后本页会自动变为成功。</p>';
      } else if (item.state === 'review') {
        // 变更 014：区分「超时未核对 / 已解锁 / 创建结果未知」，恢复方式是重新点「结算」。
        body += '<p class="muted">' + esc(item.externalClosedAt ? '原支付单已关闭；顾客未支付请重新点「结算」发起收款。'
          : item.externalOrderId ? '收款支付单已超时或需核对，请点「刷新状态」查询。核实实际到账后才能点「确认到账」。'
          : '支付单创建结果未确认，请联系部署人员核对；顾客已支付的请点「确认到账」。') + '</p>';
      } else if (item.state === 'creating') {
        body += '<p class="muted">正在创建收款单，请稍后点「刷新状态」。</p>';
      }
      body += item.orders.map(function (order) {
        return '<div class="card"><strong>' + esc(order.orderNo) + ' · ¥' + money(order.totalCents) + '</strong><p>' +
          (order.items || []).map(function (line) {
            var specs = []; try { specs = JSON.parse(line.specs_json || '[]'); } catch (error) {}
            return esc(line.name + (specs.length ? '（' + specs.join(' / ') + '）' : '') + ' × ' + line.quantity + (line.note ? '，备注：' + line.note : ''));
          }).join('、') + '</p></div>';
      }).join('');
      if (item.state === 'review' && item.externalOrderId && !item.externalClosedAt) {
        body += '<button class="btn-line" id="checkoutCloseRemote">核实未付款后关闭旧支付单</button>';
      }
      if (item.state === 'review' && item.externalClosedAt) {
        body += '<button class="btn-line" id="checkoutPreview">返回结算预览</button>';
      }
      if (item.state === 'waiting' || item.state === 'review') {
        body += '<button class="btn-block" id="manualConfirm">确认到账</button>';
      }
      body += '<button class="btn-line" id="checkoutRefresh">刷新状态</button>';
      if (!replaceSheet(sheet, body)) { return; }
      state.checkoutSheet = { id: item.id, refresh: function () { refresh(item.id); } };
      var closeRemote = sheet.querySelector('#checkoutCloseRemote');
      if (closeRemote) { closeRemote.onclick = function () {
        if (!window.confirm('请先核实顾客未付款，且已停止扫码。确认关闭旧支付单？')) { return; }
        closeRemote.disabled = true;
        api('/merchant/checkouts/' + encodeURIComponent(item.id) + '/close', { method: 'POST', body: {} })
          .then(function (result) {
            if (sheet !== sheetNode) { return; }
            if (result.state === 'review' && result.externalClosedAt) { load(); return; }
            showCheckout(result);
            if (result.state === 'review') { toast('未能核实旧支付单已关闭，请核对到账情况'); }
          }).catch(showError);
      }; }
      var preview = sheet.querySelector('#checkoutPreview');
      if (preview) { preview.onclick = load; }
      var manual = sheet.querySelector('#manualConfirm');
      if (manual) { manual.onclick = function () {
        if (!window.confirm('确认顾客已实际支付 ¥' + money(item.totalCents) + '？')) { return; }
        manual.disabled = true;
        api('/merchant/checkouts/' + encodeURIComponent(item.id) + '/confirm', { method: 'POST', body: { reason: '商家手动核对到账' } })
          .then(showCheckout).catch(function (error) { toast(error.message || '操作结果未知，请刷新核对'); manual.disabled = false; });
      }; }
      sheet.querySelector('#checkoutRefresh').onclick = function () { refresh(item.id); };
      if (item.state === 'waiting') {
        var box = sheet.querySelector('#checkoutQr');
        // 变更 014：所有结算入口统一优先展示商家上传的静态收款码图片；
        // 留存图片不可用时回退展示结算单收款码。
        function fallbackQr() {
          if (sheet !== sheetNode || !box || sheet.querySelector('#checkoutQr') !== box) { return; }
          box.textContent = '正在加载备用收款码…';
          api('/merchant/checkouts/' + encodeURIComponent(item.id) + '/qr').then(function (data) {
            if (sheet === sheetNode && box && sheet.querySelector('#checkoutQr') === box) { box.innerHTML = data.svg; }
          }).catch(function (error) {
            if (sheet === sheetNode && box && sheet.querySelector('#checkoutQr') === box) { box.textContent = error.message || '收款码暂不可用，请刷新重试'; }
          });
        }
        api('/merchant/checkouts/' + encodeURIComponent(item.id) + '/code-image').then(function (data) {
          if (sheet !== sheetNode || !box || sheet.querySelector('#checkoutQr') !== box) { return; }
          var image = document.createElement('img');
          image.className = 'qr-image';
          image.alt = '商家收款码图片';
          image.onerror = fallbackQr;
          image.src = 'data:' + (data.mime || 'image/png') + ';base64,' + data.image;
          box.textContent = '';
          box.appendChild(image);
        }).catch(fallbackQr);
      }
      if (item.state === 'paid') { ctx.onPaid(); }
    }
    function refresh(id) { api('/merchant/checkouts/' + encodeURIComponent(id)).then(showCheckout).catch(showError); }
    function load() {
      if (sheet !== sheetNode) { return; }
      state.checkoutSheet = null;
      ctx.preview().then(function (data) {
        if (data.checkout) { showCheckout(data.checkout); return; }
        var orders = data.orders || [], channels = data.channels || [];
        var tableName = data.tableName || (orders.length && orders[0].table ? orders[0].table.name : '桌台');
        var html = '<h3>' + esc(tableName) + '结账</h3>' +
          listenerNote() +
          '<p>该桌待结订单：' + orders.length + ' 笔</p>' +
          orders.map(function (order) { return '<div class="card"><strong>' + esc(order.no) + ' · ¥' + money(order.amount.total) + '</strong><p>' +
            (order.items || []).map(function (item) { return esc(item.name + (item.specs && item.specs.length ? '（' + item.specs.join(' / ') + '）' : '') + ' × ' + item.quantity + (item.note ? '，备注：' + item.note : '')); }).join('、') + '</p></div>'; }).join('') +
          '<p>应收合计 <strong>¥' + money(data.totalCents || 0) + '</strong></p>';
        if (!orders.length) {
          // backend-0003：无可结算订单时展示后端给出的结构化原因（打包单去向、
          // 未归属收款模式的历史订单等），而非笼统的"没有订单"。
          var hints = (data.hints && data.hints.length) ? data.hints : ['当前桌台没有可结算订单。'];
          html += hints.map(function (hint) { return '<p role="status">' + esc(hint) + '</p>'; }).join('');
        }
        else if (!channels.length) { html += '<p role="alert">尚无可用收款渠道，请先在收款设置完成配置并同步收款码。</p>'; }
        else { html += '<div class="field"><label for="checkoutChannel">收款渠道</label><select id="checkoutChannel">' +
          channels.map(function (channel) { return '<option value="' + channel + '">' + (channel === 1 ? '微信' : '支付宝') + '</option>'; }).join('') +
          '</select></div><button class="btn-block" id="checkoutStart">发起收款</button>'; }
        if (!replaceSheet(sheet, html)) { return; }
        var start = sheet.querySelector('#checkoutStart');
        if (start) { start.onclick = function () {
          start.disabled = true;
          ctx.start(Number(sheet.querySelector('#checkoutChannel').value))
            .then(showCheckout).catch(function (error) { toast(error.message || '结果未知，请刷新查看已有结算'); load(); });
        }; }
      }).catch(showError);
    }
    load();
  }

  function readQrFile(input) {
    function fileError(message) { var error = new Error(message); error.code = 'image'; return error; }
    var file = input.files && input.files[0];
    if (!file) { return Promise.resolve(''); }
    if (file.size > 2 * 1024 * 1024) { return Promise.reject(fileError('收款码图片不能超过 2 MB')); }
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result).split(',')[1] || ''); };
      reader.onerror = function () { reject(fileError('图片读取失败，请重新选择图片')); };
      reader.readAsDataURL(file);
    });
  }

  /* ---------------- 设置 ---------------- */
  function renderSettings() {
    var store = state.store || {};
    var isTester = !!(state.user && state.user.isTester);
    window.somniaRefreshListenerStatus = null;
    var html = '<div class="page settings-page">' +
      (state.storeError ? '<div class="card" id="storeRefreshError" role="alert">' + esc(state.storeError) + ' <button class="chip" id="retryStore">重试</button></div>' : '') +
      '<section class="card settings-card" aria-labelledby="settingsHoursTitle">' +
        '<h3 id="settingsHoursTitle" class="settings-card-title">' + icon('<path d="M4 10V6l2-3h12l2 3v4M4 10a2 2 0 0 0 4 0 2 2 0 0 0 4 0 2 2 0 0 0 4 0 2 2 0 0 0 4 0M5 12v8h14v-8"/>') + '营业状态</h3>' +
        '<div class="settings-status ' + (store.open ? 'is-open' : 'is-closed') + '"><div class="settings-status-copy"><span class="settings-status-dot" aria-hidden="true"></span><div><strong id="storeStatus">' + (store.open ? '在线营业' : '门店未营业') + '</strong><p>' + (store.open ? '店铺当前正常接单中' : '顾客可浏览菜单，暂不能下单') + '</p></div></div>' +
        '<button class="btn-line" id="toggleStore"' + (state.storeSaving ? ' disabled' : '') + '>' + (store.open ? '下线店铺' : '上线店铺') + '</button></div>' +
      '</section>' +
      '<section class="card settings-card" aria-labelledby="settingsBasicTitle">' +
        '<h3 id="settingsBasicTitle" class="settings-card-title">' + icon('<path d="M4 10V6l2-3h12l2 3v4M4 10a2 2 0 0 0 4 0 2 2 0 0 0 4 0 2 2 0 0 0 4 0 2 2 0 0 0 4 0M5 12v8h14v-8"/>') + '门店信息</h3>' +
        '<div class="field"><label for="storeName">门店名称</label><input id="storeName" maxlength="60" value="' + esc(store.name || '') + '"></div>' +
        '<div class="field"><label for="storeAnnouncement">门店公告</label><textarea id="storeAnnouncement" maxlength="200">' + esc(store.announcement || '') + '</textarea></div>' +
        '<div class="field"><label for="storeDiners">默认就餐人数</label><input id="storeDiners" type="number" min="1" max="20" value="' + (store.defaultDiners || 1) + '"></div>' +
        '<button class="btn-block" id="saveStore"' + (state.storeSaving ? ' disabled' : '') + '>' + (state.storeSaving ? '保存中…' : '保存门店设置') + '</button>' +
      '</section>' +
      '<section class="card settings-card" aria-labelledby="settingsAlertsTitle">' +
        '<h3 id="settingsAlertsTitle" class="settings-card-title">' + (inApp ? icon('<path d="M5 10a7 7 0 0 1 14 0v4l2 3H3l2-3ZM10 20q2 2 4 0"/>') : '') + '订单与呼叫提醒</h3>' +
        '<p>勿扰关闭本机声音和振动，订单和呼叫的提示及数量仍会更新。</p>' +
        '<button class="btn-line" id="muteAlerts" type="button" aria-pressed="' + (state.muted ? 'true' : 'false') + '">勿扰：' + (state.muted ? '已开启' : '已关闭') + '</button>' +
        '<p class="muted">声音和振动还受浏览器、系统权限及设备设置影响，请在实际设备上检查。</p>' +
      '</section>' +
      '<section class="card settings-card" aria-labelledby="settingsPaymentTitle">' +
        '<h3 id="settingsPaymentTitle" class="settings-card-title">' + icon('<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18"/>') + '收款设置</h3>' +
        '<p class="muted">上传微信或支付宝的无金额收款码，至少一种即可；只启用已配置的渠道。</p>' +
        (isTester ? '<p role="status">测试环境不支持真实收款，以下操作不可用。</p>' : '') +
        '<div class="payment-row"><span class="payment-symbol wechat" aria-hidden="true">微</span><div class="payment-name">微信收款码 <span id="wxStatus">' + (isTester ? '（测试环境不可用）' : '（加载中）') + '</span><span class="payment-file" id="wxFile"></span></div><label class="payment-upload' + (isTester ? ' is-disabled' : '') + '" for="vmqWxImage">选择图片<input id="vmqWxImage" type="file" accept="image/*"' + (isTester ? ' disabled' : '') + '></label></div>' +
        '<div class="payment-row"><span class="payment-symbol alipay" aria-hidden="true">支</span><div class="payment-name">支付宝收款码 <span id="aliStatus">' + (isTester ? '（测试环境不可用）' : '（加载中）') + '</span><span class="payment-file" id="aliFile"></span></div><label class="payment-upload' + (isTester ? ' is-disabled' : '') + '" for="vmqAliImage">选择图片<input id="vmqAliImage" type="file" accept="image/*"' + (isTester ? ' disabled' : '') + '></label></div>' +
        '<p id="paymentResult" role="status"></p><button class="btn-block" id="savePayment"' + (isTester ? ' disabled' : '') + '>保存收款设置</button>' +
      '</section>' +
      '<section class="card settings-card"><h3 class="settings-card-title">' + (inApp ? icon('<path d="M2 12h5l3-8 4 16 3-8h5"/>') : '') + '收款通知监听</h3><p id="listenerStatus">' + (isTester ? '测试环境不支持真实收款监听。' : '正在检查…') + '</p><p>请在 Android 商家 App 的呼叫页开启或关闭本机监听。</p><button class="btn-line" id="listenerRevoke"' + (isTester ? ' disabled' : '') + '>撤销设备</button><button class="btn-line" id="listenerReview"' + (isTester ? ' disabled' : '') + '>核对并恢复本机上传</button><button class="btn-line" id="listenerEvents"' + (isTester ? ' disabled' : '') + '>查看待核对线索</button><div id="listenerEventsList"></div></section>' +
      '<section class="card settings-card" id="appUpdateCard" style="display:none" aria-labelledby="settingsUpdateTitle">' +
        '<h3 id="settingsUpdateTitle" class="settings-card-title">' + (inApp ? icon('<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.5"/>') : '') + '应用版本</h3>' +
        '<p>当前版本：<strong id="appVersionLabel">—</strong></p>' +
        '<button class="btn-line" id="checkUpdate">检查更新</button>' +
        '<p class="muted">更新由官方更新服务提供，下载与安装由 Android App 完成。</p>' +
      '</section>' +
      '<p class="settings-save-hint">修改后顾客端下次请求可获取最新设置。</p></div>';
    shell(html);
    var retryStore = document.getElementById('retryStore');
    if (retryStore) { retryStore.onclick = loadView; }
    try {
      if (window.SomniaApp && typeof window.SomniaApp.checkUpdate === 'function') {
        var updateCard = document.getElementById('appUpdateCard');
        var versionLabel = document.getElementById('appVersionLabel');
        var checkUpdateButton = document.getElementById('checkUpdate');
        if (updateCard) { updateCard.style.display = ''; }
        if (versionLabel) {
          var version = typeof window.SomniaApp.appVersion === 'function' ? String(window.SomniaApp.appVersion() || '') : '';
          versionLabel.textContent = version ? 'v' + version : '未知';
        }
        if (checkUpdateButton) {
          checkUpdateButton.onclick = function () {
            var button = this;
            if (button.disabled) { return; }
            button.disabled = true;
            button.textContent = '正在检查…';
            try { window.SomniaApp.checkUpdate(); toast('正在检查更新…'); }
            catch (e) { toast('检查更新失败，请稍后重试'); }
            setTimeout(function () { button.disabled = false; button.textContent = '检查更新'; }, 3000);
          };
        }
      }
    } catch (e) { /* 旧 APK 没有更新桥方法时保持隐藏 */ }
    document.getElementById('muteAlerts').onclick = function () {
      state.muted = !state.muted;
      this.setAttribute('aria-pressed', String(state.muted));
      this.textContent = '勿扰：' + (state.muted ? '已开启' : '已关闭');
      try { localStorage.setItem('somnia:merchant:muted', state.muted ? '1' : '0'); }
      catch (e) { toast('设置仅在本次使用期间有效'); }
    };
    var listenerLabels = { unpaired: '监听未开启', offline: '监听未开启', vmq_unavailable: '监听未开启', review: '监听未开启', online: '门店监听设备在线', test_store: '监听未开启' };
    var listenerStatus = document.getElementById('listenerStatus');
    if (listenerStatus && !isTester) {
      window.somniaRefreshListenerStatus = function () {
        if (state.listenerLoading || !document.getElementById('listenerStatus')) { return; }
        state.listenerLoading = true;
        document.getElementById('listenerStatus').textContent = '正在检查…';
        api('/merchant/payment-listener/status').then(function (data) {
          if (state.user && !state.user.isTester && document.getElementById('listenerStatus')) { document.getElementById('listenerStatus').textContent = listenerLabels[data.state] || '状态未知，请检查'; }
        }).catch(function () { if (state.user && !state.user.isTester && document.getElementById('listenerStatus')) { document.getElementById('listenerStatus').textContent = '后端不可达，请重试'; } }).finally(function () { state.listenerLoading = false; state.listenerCheckedAt = Date.now(); });
      };
      window.somniaRefreshListenerStatus();
      document.getElementById('listenerReview').onclick = function () {
        if (/SomniaStationApp\//.test(navigator.userAgent) && window.location.protocol === 'https:') nativeListenerCommand('review');
        else toast('请在 Android 商家 App 中核对本机上传状态');
      };
      document.getElementById('listenerEvents').onclick = function () {
        api('/merchant/payment-listener/events').then(function (data) {
          var list = document.getElementById('listenerEventsList'); if (!list) { return; }
          var entries = (data.list || []).filter(function (e) { return (e.state === 'review' || e.state === 'received') && !e.resolution; });
          list.innerHTML = entries.length ? entries.map(function (e, i) { return '<p>' + esc(e.created_at) + ' · ' + (e.channel === 1 ? '微信' : '支付宝') + ' · ' + esc((e.amount_cents / 100).toFixed(2)) + ' 元 <button class="btn-line" data-listener-index="' + i + '">记录核对结果</button></p>'; }).join('') : '<p>没有待核对线索</p>';
          list.querySelectorAll('[data-listener-index]').forEach(function (button) { button.onclick = function () {
            var entry = entries[Number(button.getAttribute('data-listener-index'))];
            var reason = window.prompt('请对照 Vmq、实际收款账户及结算记录，填写核对结果');
            if (!reason || !reason.trim()) { return; }
            api('/merchant/payment-listener/events/' + encodeURIComponent(entry.event_id) + '/resolve', { method: 'POST', body: { deviceId: entry.device_id, reason: reason.trim() } }).then(function () { toast('已记录核对结果'); renderSettings(); }).catch(function (error) { toast(error.message); });
          }; });
        }).catch(function (error) { toast(error.message); });
      };
      document.getElementById('listenerRevoke').onclick = function () {
        if (!window.confirm('撤销当前设备？未核对的收款记录将继续保留。')) { return; }
        api('/merchant/payment-listener/revoke', { method: 'POST' }).then(function () { toast('已撤销设备'); renderSettings(); }).catch(function (error) { toast(error.message); });
      };
    }
    function refreshPaymentStatus() {
      return api('/merchant/payment-codes').then(function (data) {
        if (!document.getElementById('wxStatus')) { return; }
        document.getElementById('wxStatus').textContent = data.wechatVerified ? '（已配置）' : '（未验证）';
        document.getElementById('aliStatus').textContent = data.alipayVerified ? '（已配置）' : '（未验证）';
        if (data.reconciliationRequired) { document.getElementById('paymentResult').textContent = '上次同步结果待核对，请联系部署人员。'; }
      }).catch(function () { var result = document.getElementById('paymentResult'); if (result) { result.textContent = '配置状态加载失败，请刷新重试。'; } });
    }
    if (!state.user || !state.user.isTester) { refreshPaymentStatus(); }
    var savePaymentButton = document.getElementById('savePayment');
    [['vmqWxImage', 'wxFile'], ['vmqAliImage', 'aliFile']].forEach(function (pair) {
      var input = document.getElementById(pair[0]);
      if (input) { input.onchange = function () { document.getElementById(pair[1]).textContent = input.files.length ? input.files[0].name : ''; }; }
    });
    if (savePaymentButton) { savePaymentButton.onclick = function () {
      var button = this, result = document.getElementById('paymentResult');
      var wxInput = document.getElementById('vmqWxImage'), aliInput = document.getElementById('vmqAliImage');
      if (button.disabled) { return; }
      button.disabled = true; button.textContent = '保存中…'; result.textContent = '正在校验并同步收款码，请稍候…';
      wxInput.disabled = true; aliInput.disabled = true;
      Promise.all([readQrFile(wxInput), readQrFile(aliInput)]).then(function (files) {
        return api('/merchant/payment-codes', { method: 'PUT', body: { wechatImage: files[0], alipayImage: files[1] } });
      }).then(function () { wxInput.value = ''; aliInput.value = ''; document.getElementById('wxFile').textContent = ''; document.getElementById('aliFile').textContent = ''; result.textContent = '保存成功，桌台结算已启用。'; return refreshPaymentStatus(); })
        .catch(function (error) { result.textContent = error.code ? error.message : '保存结果未知，请刷新状态并联系部署人员核对。'; refreshPaymentStatus(); })
        .finally(function () { button.disabled = false; button.textContent = '保存收款设置'; wxInput.disabled = false; aliInput.disabled = false; });
    }; }
    document.getElementById('toggleStore').onclick = function () {
      if (state.storeSaving) { return; }
      var button = this;
      state.storeSaving = true;
      button.disabled = true;
      document.getElementById('saveStore').disabled = true;
      api('/merchant/store', { method: 'PUT', body: { open: !store.open } }).then(function (data) {
        state.store = data;
        toast(data.open ? '店铺已上线' : '店铺已下线');
      }).catch(function () {
        toast('状态更新失败，请刷新后确认并重试');
      }).finally(function () {
        state.storeSaving = false;
        if (state.view === 'settings') { renderSettings(); }
      });
    };
    document.getElementById('saveStore').onclick = function () {
      if (state.storeSaving) { return; }
      var name = document.getElementById('storeName').value.trim();
      var announcement = document.getElementById('storeAnnouncement').value;
      var dinersText = document.getElementById('storeDiners').value, diners = Number(dinersText);
      if (!name || name.length > 60) { toast('门店名称须为 1 至 60 个字'); return; }
      if (announcement.length > 200) { toast('门店公告不能超过 200 个字'); return; }
      if (!dinersText || !Number.isInteger(diners) || diners < 1 || diners > 20) { toast('默认人数须为 1 至 20 的整数'); return; }
      var button = this;
      state.storeSaving = true; button.disabled = true; button.textContent = '保存中…';
      api('/merchant/store', {
        method: 'PUT',
        body: {
          name: name,
          announcement: announcement,
          defaultDiners: diners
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
    // 快速重开时移除退场中的旧面板，避免同名控件和旧收款码同时存在。
    var leaving = document.querySelector('.sheet[data-leaving]');
    if (leaving) { leaving.remove(); }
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
    var opening = sheetNode;
    requestAnimationFrame(function () { if (opening === sheetNode) { opening.classList.add('show'); } });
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
    node.setAttribute('data-leaving', '');
    node.setAttribute('inert', '');
    $mask.classList.remove('show');
    sheetNode = null;
    state.checkoutSheet = null;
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
      if (inApp) { window.StationLayout.syncCounts(data); }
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
    var request = ++state.dishesRequest;
    state.dishesLoading = true; state.dishesError = '';
    if (state.view === 'dishes') { renderDishes(); }
    return Promise.all([api('/merchant/dishes'), api('/merchant/categories')]).then(function (results) {
      if (request !== state.dishesRequest) { return; }
      state.dishes = results[0].list || [];
      state.categories = results[1].list || [];
      state.dishesLoaded = true;
    }).catch(function (error) {
      if (request === state.dishesRequest) { state.dishesError = (state.dishesLoaded ? '刷新失败，显示的是上次结果：' : '菜品加载失败：') + error.message; }
      throw error;
    }).finally(function () {
      if (request !== state.dishesRequest) { return; }
      state.dishesLoading = false;
      if (state.view === 'dishes') { renderDishes(); }
    });
  }

  function loadTables(onlyIfChanged) {
    var request = ++state.tablesRequest, hadError = !!state.tablesError;
    return api('/merchant/tables').then(function (data) {
      if (request !== state.tablesRequest) { return; }
      var next = data.list || [];
      var changed = JSON.stringify(state.tables) !== JSON.stringify(next);
      state.tables = next;
      state.tablesLoaded = true; state.tablesError = '';
      if (state.view === 'tables' && (!onlyIfChanged || changed || hadError || !$app.querySelector('.table-grid'))) { renderTables(); }
    }).catch(function (error) {
      if (request === state.tablesRequest) {
        state.tablesError = (state.tablesLoaded ? '刷新失败，显示的是上次结果：' : '桌台加载失败：') + error.message;
        if (state.view === 'tables') { renderTables(); }
      }
      throw error;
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
    else if (state.view === 'dishes') { loadDishes().catch(function () {}); }
    else if (state.view === 'tables') { loadTables().catch(function () {}); }
    else if (state.view === 'calls') { state.vmqStatus = 'checking'; state.vmqMessage = ''; updateVmqIndicator(); loadVmqStatus(); loadCalls(); }
    else if (state.view === 'stats') { loadStats(); }
    else if (state.view === 'settings') {
      // Do not overwrite fields if the user started editing while the refresh was in flight.
      var fields = ['storeName', 'storeAnnouncement', 'storeDiners'];
      var before = fields.map(function (id) { var node = document.getElementById(id); return node && node.value; });
      var cachedStore = state.store || {};
      var savedValues = [cachedStore.name || '', cachedStore.announcement || '', String(cachedStore.defaultDiners || 1)];
      var pristine = before.every(function (value, index) { return value === savedValues[index]; });
      loadStore().then(function () {
        if (state.view !== 'settings' || state.storeSaving) { return; }
        state.storeError = '';
        var unchanged = fields.every(function (id, index) { var node = document.getElementById(id); return node && node.value === before[index]; });
        if (unchanged && pristine) { renderSettings(); }
        else { var oldError = document.getElementById('storeRefreshError'); if (oldError) { oldError.remove(); } }
      }).catch(function (error) {
        if (error.staleSession || state.view !== 'settings') { return; }
        state.storeError = '门店设置刷新失败，显示的是上次结果：' + error.message;
        var previous = document.getElementById('storeRefreshError');
        if (previous) { previous.remove(); }
        var alert = document.createElement('div');
        alert.id = 'storeRefreshError'; alert.className = 'card'; alert.setAttribute('role', 'alert');
        alert.appendChild(document.createTextNode(state.storeError + ' '));
        var retry = document.createElement('button'); retry.className = 'chip'; retry.id = 'retryStore'; retry.textContent = '重试'; retry.onclick = loadView;
        alert.appendChild(retry);
        var page = $app.querySelector('.settings-page'); if (page) { page.insertBefore(alert, page.firstChild); }
      });
    }
  }

  /* ---------------- 前台事件轮询与待接单对账 ---------------- */
  function reconcilePending() {
    return api('/merchant/orders/pending-snapshot').then(function (data) {
      if (!Array.isArray(data.orderIds)) { throw new Error('待接单快照无效'); }
      var next = {};
      data.orderIds.forEach(function (id) { next[id] = true; });
      var added = state.pendingIds === null ? 0 : Object.keys(next).filter(function (id) { return !state.pendingIds[id]; }).length;
      state.pendingIds = next;
      if (added) { notifyNewOrder(added); }
    });
  }

  function reconcileCalls() {
    return api('/merchant/service-calls?status=pending').then(function (data) {
      var list = data.list || [];
      var next = {};
      list.forEach(function (call) { next[call.id] = true; });
      var added = state.callIds === null ? 0 : Object.keys(next).filter(function (id) { return !state.callIds[id]; }).length;
      state.callIds = next;
      var badge = document.querySelector('[data-call-badge]');
      if (badge) { var count = Object.keys(next).length; badge.textContent = count; badge.hidden = !count; }
      if (added) { notifyServiceCalls(added); }
      // backend-0003：待处理的结账呼叫（含登录前已产生的）自动弹结算抽屉；
      // API 按创建时间倒序返回，最新呼叫优先。
      list.forEach(function (call) {
        if (call.kind === 'bill' && call.checkoutRequired) { autoOpenCallCheckout(call.id); }
      });
    });
  }

  function drainEvents() {
    // F-M014：仅在启动后的第一次轮询传 first=1（服务端跳过历史事件）；此后游标为 0 也必须
    // 真实轮询，否则登录后产生的第一个 checkout.paid 事件会被 firstPoll 分支静默跳过。
    var firstPoll = !state.eventsBooted;
    return api('/merchant/orders/events?since=' + state.cursor + (firstPoll ? '&first=1' : '')).then(function (data) {
      var events = data.events || [];
      // Advance only after the current pending list and badge were fetched successfully.
      return Promise.all([reconcilePending(), refreshCounts()]).then(function () {
        state.cursor = data.cursor;
        state.eventsBooted = true;
        if (events.length === 100 && state.cursor) { return drainEvents(); }
        // F-M014：结算确认到账事件——响铃振动提醒，已打开的结算抽屉立即刷新为成功态；
        // 订单与桌台页的收款状态由本 tick 的视图刷新及通知副作用更新。
        // backend-0003：结账呼叫事件同样自动弹结算抽屉（载荷含 kind 与 checkoutRequired）。
        events.forEach(function (event) {
          if (event.type === 'checkout.paid') { notifyCheckoutPaid(event.payload || {}); }
          if (event.type === 'service_call.created' && event.payload && event.payload.kind === 'bill' && event.payload.checkoutRequired) {
            autoOpenCallCheckout(event.payload.callId);
          }
        });
      });
    });
  }

  function notifyCheckoutPaid(payload) {
    beep();
    try { if (!state.muted && navigator.vibrate) { navigator.vibrate([60, 80, 60]); } } catch (e) {}
    toast('桌台「' + (payload.tableName || '') + '」结算到账 ¥' + money(payload.totalCents));
    var sheet = state.checkoutSheet;
    if (sheet && payload.checkoutId && sheet.id === payload.checkoutId && typeof sheet.refresh === 'function') { sheet.refresh(); }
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
    if (!state.token || state.booting || state.polling || document.hidden) { return; }
    var epoch = state.authEpoch;
    state.polling = true;
    if (state.view === 'calls' && Date.now() - state.vmqCheckedAt >= 30000) { loadVmqStatus(); }
    if (state.view === 'settings' && Date.now() - state.listenerCheckedAt >= 30000 && window.somniaRefreshListenerStatus) { window.somniaRefreshListenerStatus(); }
    return Promise.all([drainEvents(), reconcileCalls().catch(function () {})]).then(function () {
      if (state.view === 'orders' && !state.orderLoading) { return refreshOrders().then(renderCurrentOrders); }
      if (state.view === 'calls' && !state.callLoading) { return loadCalls(); }
      if (state.view === 'tables' && !sheetNode && !Object.keys(state.tableBusy).length) { return loadTables(true); }
    }).catch(function () {
      // Keep the previous cursor and snapshot; the next tick retries reconciliation.
    }).finally(function () { if (epoch === state.authEpoch) { state.polling = false; } });
  }

  document.addEventListener('visibilitychange', function () { if (!document.hidden) { tick(); } });
  window.addEventListener('online', tick);

  /* ---------------- 启动 ---------------- */
  function boot() {
    if (state.booting) { return; }
    var stored = null, session = savedSession();
    try { stored = localStorage.getItem(TOKEN_KEY); } catch (e) {}
    if (session) { stored = session.accessToken; }
    if (!stored) { renderLogin(''); return; }
    var epoch = state.authEpoch;
    state.booting = true;
    state.token = stored;
    api('/auth/merchant/me').then(function (data) {
      state.user = data.user;
      return loadStore();
    }).then(function () {
      return Promise.all([refreshCounts(), refreshOrders(), loadTables(), reconcilePending(), reconcileCalls().catch(function () {})]);
    }).then(function () {
      if (epoch !== state.authEpoch) { return; }
      state.view = 'orders';
      render();
      state.booting = false;
      startPolling();
    }).catch(function (error) {
      if (epoch !== state.authEpoch) { return; }
      state.booting = false;
      if (!state.token) { return; }
      stopPolling();
      $app.innerHTML = '<div class="login"><h2>暂时无法连接</h2><p>' + esc(error.message) + '</p><button class="btn-block" id="retryBoot">重试</button><button class="btn-line" id="offlineLogout">退出本机</button></div>';
      document.getElementById('retryBoot').onclick = boot;
      document.getElementById('offlineLogout').onclick = logout;
    });
  }

  function startWorkbench() {
    recoverJournal().then(boot).catch(function (error) {
      $app.innerHTML = '<div class="login"><h2>暂时无法恢复登录</h2><p>' + esc(error.message) + '</p><button class="btn-block" id="retryJournal">重试</button></div>';
      document.getElementById('retryJournal').onclick = function () { window.location.reload(); };
    });
  }
  if (inApp) {
    var layoutScript = document.createElement('script');
    layoutScript.src = '/static/merchant/android.js?v=3';
    layoutScript.onload = startWorkbench;
    layoutScript.onerror = function () {
      inApp = false;
      document.getElementById('workbenchTheme').href = '/static/merchant/style.css?v=37';
      startWorkbench();
    };
    document.head.appendChild(layoutScript);
  } else {
    startWorkbench();
  }
})();

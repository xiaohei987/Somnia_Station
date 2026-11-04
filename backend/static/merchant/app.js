/* Somnia Station · 商家工作台（手机浏览器 / 电脑浏览器通用）
 * 覆盖 PRD 商家端：US-M001 登录、US-M002 新单提醒、US-M003 订单流转、
 * US-M004 菜品管理、US-M005 桌台与二维码、US-M006 门店设置、US-M007 统计
 */
(function () {
  'use strict';

  var API = '/api/v1';
  var TOKEN_KEY = 'somnia:merchant:token';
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

  var state = {
    token: null,
    user: null,
    store: null,
    view: 'orders',
    orderTab: 'pending_all',
    orders: [],
    counts: {},
    dishes: [],
    categories: [],
    tables: [],
    summary: null,
    topToday: [],
    topWeek: [],
    revenue: null,
    cursor: 0,
    firstPoll: true,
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

  function api(path, options) {
    options = options || {};
    var headers = {};
    if (options.body !== undefined) { headers['Content-Type'] = 'application/json'; }
    if (state.token) { headers.Authorization = 'Bearer ' + state.token; }
    return fetch(API + path, {
      method: options.method || 'GET',
      headers: headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      cache: 'no-store'
    }).then(function (response) {
      return response.json().catch(function () { return { code: 5000, message: '网络异常' }; });
    }).then(function (payload) {
      if (payload && payload.code === 0) { return payload.data; }
      var error = new Error((payload && payload.message) || '请求失败');
      error.code = payload ? payload.code : -1;
      if (error.code === 4010 || error.code === 4011) { logout(true); }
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
    try { if (navigator.vibrate) { navigator.vibrate([60, 80, 60]); } } catch (e) {}
    toast('🔔 有 ' + count + ' 个新订单，请及时接单');
  }

  /* ---------------- 登录 ---------------- */
  function renderLogin(message) {
    stopPolling();
    $app.innerHTML = '' +
      '<div class="login">' +
        '<h2>商家工作台</h2>' +
        '<p>Somnia Station · 堂食扫码点餐</p>' +
        (message ? '<div class="card" style="color:#b3271e;background:#fdecea">' + esc(message) + '</div>' : '') +
        '<div class="field"><label>账号</label><input id="username" autocomplete="username" placeholder="manager"></div>' +
        '<div class="field"><label>密码</label><input id="password" type="password" autocomplete="current-password" placeholder="密码"></div>' +
        '<button class="btn-block" id="doLogin">登录</button>' +
        '<p style="margin-top:18px;text-align:center;font-size:12px;color:#9aa1aa">演示账号：manager / manager123（店长）· staff / staff123（店员）</p>' +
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
    api('/auth/merchant/login', { method: 'POST', body: { username: username, password: password } })
      .then(function (data) {
        state.token = data.accessToken;
        state.user = data.user;
        try { localStorage.setItem(TOKEN_KEY, data.accessToken); } catch (e) {}
        boot();
      })
      .catch(function (error) { toast(error.message); });
  }

  function logout(silent) {
    state.token = null;
    state.user = null;
    try { localStorage.removeItem(TOKEN_KEY); } catch (e) {}
    stopPolling();
    if (!silent) { toast('已退出登录'); }
    renderLogin(silent ? '登录已过期，请重新登录' : '');
  }

  /* ---------------- 外壳 ---------------- */
  function tabsFor() {
    var tabs = [
      { key: 'orders', label: '订单', ic: '🧾' },
      { key: 'dishes', label: '菜品', ic: '🍲' },
      { key: 'tables', label: '桌台', ic: '🪑' },
      { key: 'stats', label: '统计', ic: '📊' }
    ];
    if (state.user && state.user.role === 'manager') {
      tabs.push({ key: 'settings', label: '设置', ic: '⚙️' });
    }
    return tabs;
  }

  function shell(content) {
    var tabs = tabsFor();
    var pending = (state.counts.pendingTotal || 0);
    var html = '' +
      '<div class="topbar">' +
        '<div class="meta"><h1>' + esc(state.store ? state.store.name : '门店') + '</h1>' +
        '<div class="sub">' + esc(state.user ? state.user.displayName : '') + ' · ' +
        (state.user && state.user.role === 'manager' ? '店长' : '店员') + '</div></div>' +
        '<button class="pill ' + (pending ? 'alert' : '') + '" id="pendingPill">待处理 ' + pending + '</button>' +
        '<button class="pill" id="logoutBtn">退出</button>' +
      '</div>' + content +
      '<div class="tabbar">' + tabs.map(function (tab) {
        var badge = tab.key === 'orders' && pending ? '<b class="dot">' + pending + '</b>' : '';
        return '<button data-view="' + tab.key + '" class="' + (state.view === tab.key ? 'active' : '') + '">' +
          badge + '<span class="ic">' + tab.ic + '</span>' + tab.label + '</button>';
      }).join('') + '</div>';
    $app.innerHTML = html;

    document.getElementById('logoutBtn').onclick = function () { logout(); };
    document.getElementById('pendingPill').onclick = function () {
      state.view = 'orders'; state.orderTab = 'pending_all'; render(); refreshOrders();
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
    else if (state.view === 'stats') { renderStats(); }
    else if (state.view === 'settings') { renderSettings(); }
  }

  /* ---------------- 订单 ---------------- */
  function renderOrders() {
    var counts = state.counts || {};
    var segHtml = ORDER_TABS.map(function (tab) {
      var count = tab.key === 'pending_all' ? (counts.pendingTotal || 0) : (counts[tab.key] || 0);
      return '<button data-tab="' + tab.key + '" class="' + (state.orderTab === tab.key ? 'active' : '') + '">' +
        tab.label + (count ? ' ' + count : '') + '</button>';
    }).join('');

    var list = state.orders || [];
    var body;
    if (!list.length) {
      body = '<div class="empty"><div class="ic">✅</div><p>暂无订单，保持关注</p></div>';
    } else {
      body = list.map(orderCard).join('');
    }
    shell('<div class="page"><div class="seg" id="orderSeg">' + segHtml + '</div>' + body + '</div>');

    document.getElementById('orderSeg').addEventListener('click', function (event) {
      var button = event.target.closest('button[data-tab]');
      if (!button) { return; }
      state.orderTab = button.getAttribute('data-tab');
      renderOrders();
      refreshOrders();
    });
    bindOrderActions();
  }

  function statusTag(status) {
    var text = { pending_pay: '待支付', pending_accept: '待接单', cooking: '制作中', completed: '已完成', cancelled: '已取消' };
    return '<span class="tag ' + status + '">' + (text[status] || status) + '</span>';
  }

  function orderCard(order) {
    var items = (order.items || []).map(function (item) {
      return '<div class="row"><span>' + esc(item.name) + ' × ' + item.quantity + '</span><b>¥' + money(item.subtotal) + '</b></div>';
    }).join('');
    var note = order.note ? '<div class="note">备注：' + esc(order.note) + '</div>' : '';
    var reject = order.rejectReason ? '<div class="note">拒单原因：' + esc(order.rejectReason) + '</div>' : '';
    var ops = '';
    if (order.status === 'pending_pay') {
      ops = '<button class="primary" data-act="pay" data-id="' + order.orderId + '">确认收款并接单</button>' +
        '<button class="danger" data-act="reject" data-id="' + order.orderId + '">拒单</button>';
    } else if (order.status === 'pending_accept') {
      ops = '<button class="primary" data-act="accept" data-id="' + order.orderId + '">接单</button>' +
        '<button class="danger" data-act="reject" data-id="' + order.orderId + '">拒单</button>';
    } else if (order.status === 'cooking') {
      ops = '<button class="dark" data-act="complete" data-id="' + order.orderId + '">出餐完成</button>';
    }
    return '' +
      '<div class="card ' + (order.status === 'pending_accept' || order.status === 'pending_pay' ? 'urgent' : '') + '">' +
        '<div class="card-head">' +
          '<span class="table">' + esc(order.table ? order.table.name : '—') + '</span>' +
          statusTag(order.status) +
          '<span class="when">' + timeText(order.createdAt) + '</span>' +
        '</div>' +
        '<div class="items">' + items + '</div>' +
        note + reject +
        '<div class="amount"><span>' + order.diners + ' 人 · 共 ' + order.amount.itemCount + ' 件</span>' +
        '<b>¥' + money(order.amount.total) + '</b></div>' +
        (ops ? '<div class="ops">' + ops + '</div>' : '') +
      '</div>';
  }

  function bindOrderActions() {
    Array.prototype.forEach.call($app.querySelectorAll('.ops button[data-act]'), function (button) {
      button.onclick = function () {
        var orderId = button.getAttribute('data-id');
        var act = button.getAttribute('data-act');
        if (act === 'accept' || act === 'pay') {
          if (!window.confirm(act === 'accept' ? '确认接单？接单后开始制作' : '确认已收到顾客付款？')) { return; }
          button.disabled = true;
          api('/merchant/orders/' + orderId + '/' + (act === 'accept' ? 'accept' : 'confirm-payment'), { method: 'POST' })
            .then(function () { toast(act === 'accept' ? '已接单，开始制作' : '已确认收款并接单'); refreshOrders(); refreshCounts(); })
            .catch(function (error) { toast(error.message); button.disabled = false; });
        } else if (act === 'complete') {
          if (!window.confirm('确认已出餐完成？')) { return; }
          button.disabled = true;
          api('/merchant/orders/' + orderId + '/complete', { method: 'POST' })
            .then(function () { toast('订单已完成'); refreshOrders(); refreshCounts(); })
            .catch(function (error) { toast(error.message); button.disabled = false; });
        } else if (act === 'reject') {
          openRejectSheet(orderId);
        }
      };
    });
  }

  function openRejectSheet(orderId) {
    var html = '<h3>拒单原因</h3>' +
      '<div class="seg" style="flex-wrap:wrap;overflow:visible">' +
      REJECT_REASONS.map(function (reason, index) {
        return '<button data-reason="' + esc(reason) + '" class="' + (index === 0 ? 'active' : '') + '">' + esc(reason) + '</button>';
      }).join('') + '</div>' +
      '<div class="field"><input id="rejectOther" placeholder="其他原因（可选）"></div>' +
      '<button class="btn-block" id="confirmReject" style="background:#e8422b">确认拒单</button>';
    var sheet = openSheet(html);
    var chosen = REJECT_REASONS[0];
    sheet.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-reason]');
      if (!button) { return; }
      chosen = button.getAttribute('data-reason');
      Array.prototype.forEach.call(sheet.querySelectorAll('button[data-reason]'), function (item) {
        item.classList.toggle('active', item === button);
      });
    });
    sheet.querySelector('#confirmReject').onclick = function () {
      var other = (sheet.querySelector('#rejectOther').value || '').trim();
      var reason = other || chosen;
      api('/merchant/orders/' + orderId + '/reject', { method: 'POST', body: { reason: reason } })
        .then(function () { closeSheet(); toast('已拒单'); refreshOrders(); refreshCounts(); })
        .catch(function (error) { toast(error.message); });
    };
  }

  /* ---------------- 菜品 ---------------- */
  function renderDishes() {
    var grouped = {};
    state.dishes.forEach(function (dish) { (grouped[dish.categoryId] = grouped[dish.categoryId] || []).push(dish); });
    var html = '<div class="page">' +
      '<div class="seg"><button class="active" style="flex:1;text-align:center">共 ' + state.dishes.length + ' 道菜</button>' +
      '<button id="addDishBtn" style="flex:1;text-align:center">+ 新增菜品</button></div>';
    state.categories.forEach(function (category) {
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
        api('/merchant/dishes/' + dishId + '/status', { method: 'PATCH', body: { status: status } })
          .then(function () {
            toast('已更新，顾客端 10 秒内生效');
            return loadDishes();
          })
          .catch(function (error) { toast(error.message); });
      };
    });
    document.getElementById('addDishBtn').onclick = openDishForm;
    Array.prototype.forEach.call($app.querySelectorAll('.dish-row .info'), function (node) {
      node.onclick = function () {
        var id = node.parentNode.getAttribute('data-dish');
        var dish = state.dishes.filter(function (item) { return item.id === id; })[0];
        if (dish) { openDishForm(dish); }
      };
    });
  }

  function openDishForm(dish) {
    var editing = !!dish;
    var categoryOptions = state.categories.map(function (category) {
      var selected = editing && dish.categoryId === category.id ? ' selected' : '';
      return '<option value="' + category.id + '"' + selected + '>' + esc(category.name) + '</option>';
    }).join('');
    var html = '<h3>' + (editing ? '编辑菜品' : '新增菜品') + '</h3>' +
      '<div class="field"><label>名称 *</label><input id="dishName" value="' + esc(editing ? dish.name : '') + '"></div>' +
      '<div class="field"><label>价格（元）*</label><input id="dishPrice" type="number" step="0.01" min="0" value="' +
        (editing ? (dish.price / 100).toFixed(2) : '') + '"></div>' +
      '<div class="field"><label>分类 *</label><select id="dishCategory">' + categoryOptions + '</select></div>' +
      '<div class="field"><label>描述</label><textarea id="dishDesc">' + esc(editing ? dish.description : '') + '</textarea></div>' +
      '<div class="field"><label>图片（可选，jpg/png）</label><input id="dishImage" type="file" accept="image/*"></div>' +
      (editing && dish.image ? '<div class="muted" style="margin-bottom:10px">当前图片：' + esc(dish.image) + '</div>' : '') +
      '<button class="btn-block" id="saveDish">保存</button>' +
      (editing ? '<button class="btn-line" id="deleteDish" style="margin-top:8px;color:#e8422b">删除菜品</button>' : '');
    var sheet = openSheet(html);
    var imageUrl = editing ? dish.image : '';

    sheet.querySelector('#dishImage').onchange = function (event) {
      var file = event.target.files && event.target.files[0];
      if (!file) { return; }
      if (file.size > 5 * 1024 * 1024) { toast('图片不要超过 5MB'); return; }
      toast('上传中…');
      fetch(API + '/merchant/uploads?filename=' + encodeURIComponent(file.name), {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + state.token, 'Content-Type': file.type || 'image/jpeg' },
        body: file
      }).then(function (response) { return response.json(); })
        .then(function (payload) {
          if (payload.code === 0) { imageUrl = payload.data.url; toast('图片已上传'); }
          else { toast(payload.message); }
        }).catch(function () { toast('上传失败'); });
    };

    sheet.querySelector('#saveDish').onclick = function () {
      var name = (sheet.querySelector('#dishName').value || '').trim();
      var priceYuan = parseFloat(sheet.querySelector('#dishPrice').value || '0');
      var categoryId = sheet.querySelector('#dishCategory').value;
      var description = sheet.querySelector('#dishDesc').value || '';
      if (!name) { toast('请填写菜品名称'); return; }
      if (!(priceYuan >= 0)) { toast('请填写正确价格'); return; }
      var body = {
        name: name,
        price: Math.round(priceYuan * 100),
        categoryId: categoryId,
        description: description,
        image: imageUrl || ''
      };
      var request = editing
        ? api('/merchant/dishes/' + dish.id, { method: 'PUT', body: body })
        : api('/merchant/dishes', { method: 'POST', body: body });
      request.then(function () {
        closeSheet();
        toast('已保存');
        loadDishes();
      }).catch(function (error) { toast(error.message); });
    };

    var del = sheet.querySelector('#deleteDish');
    if (del) {
      del.onclick = function () {
        if (!window.confirm('删除菜品后不可恢复，确认？')) { return; }
        api('/merchant/dishes/' + dish.id, { method: 'DELETE' })
          .then(function () { closeSheet(); toast('已删除'); loadDishes(); })
          .catch(function (error) { toast(error.message); });
      };
    }
  }

  /* ---------------- 桌台 ---------------- */
  function renderTables() {
    var html = '<div class="page"><div class="seg">' +
      '<button class="active" style="flex:1;text-align:center">共 ' + state.tables.length + ' 张桌</button>' +
      (state.user && state.user.role === 'manager'
        ? '<button id="addTableBtn" style="flex:1;text-align:center">+ 新增桌台</button>' : '') +
      '</div><div class="table-grid">';
    state.tables.forEach(function (table) {
      html += '<div class="table-card"><div class="n">' + esc(table.name) + '</div>' +
        '<div class="st ' + table.status + '">' + (table.status === 'dining' ? '就餐中 ' + table.openOrderCount + ' 单' : '空闲') + '</div>' +
        '<div class="acts"><button class="qr" data-qr="' + table.id + '">二维码</button>' +
        '<button data-release="' + table.id + '">释放</button></div></div>';
    });
    html += '</div><p class="muted" style="margin-top:12px">点「二维码」可查看并保存桌台码；顾客扫码即进入点餐页。</p></div>';
    shell(html);

    Array.prototype.forEach.call($app.querySelectorAll('button[data-qr]'), function (button) {
      button.onclick = function () { openQrSheet(button.getAttribute('data-qr')); };
    });
    Array.prototype.forEach.call($app.querySelectorAll('button[data-release]'), function (button) {
      button.onclick = function () {
        api('/merchant/tables/' + button.getAttribute('data-release') + '/release', { method: 'POST' })
          .then(function () { toast('桌台已释放'); loadTables(); })
          .catch(function (error) { toast(error.message); });
      };
    });
    var addBtn = document.getElementById('addTableBtn');
    if (addBtn) { addBtn.onclick = openTableForm; }
  }

  function openQrSheet(tableId) {
    api('/merchant/tables/' + tableId + '/qrcode').then(function (data) {
      var html = '<h3>' + esc(data.tableName) + ' · 桌台码</h3>' +
        '<div class="qr-box" id="qrBox">' + data.svg + '</div>' +
        '<p class="muted" style="text-align:center;word-break:break-all" id="qrUrl">' + esc(data.url) + '</p>' +
        '<div class="field" style="margin-top:10px"><label>二维码地址前缀（换成手机能访问的地址，扫码才打得开）</label>' +
        '<input id="qrBase" value="' + esc(data.baseUsed) + '"></div>' +
        '<div class="seg" id="qrBasePick" style="flex-wrap:wrap;overflow:visible"></div>' +
        '<button class="btn-block" id="applyBase">用这个地址重新生成二维码</button>' +
        '<div class="field" style="margin-top:10px"><a class="btn-line" style="display:block;text-align:center;text-decoration:none;line-height:1.4" id="savePng">下载二维码 PNG（可打印 / 存相册）</a></div>' +
        '<div class="field"><button class="btn-line" id="openUrl">在新窗口打开点餐页</button></div>';
      var sheet = openSheet(html);
      var current = { url: data.url, base: data.baseUsed, code: data.tableCode };

      function refreshPng() {
        var png = sheet.querySelector('#savePng');
        png.setAttribute('href', data.pngUrl + '?scale=12&token=' + encodeURIComponent(state.token) +
          '&base=' + encodeURIComponent(current.base));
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
        api('/merchant/tables/' + tableId + '/qrcode?base=' + encodeURIComponent(base)).then(function (fresh) {
          current.url = fresh.url;
          current.base = fresh.baseUsed;
          sheet.querySelector('#qrBox').innerHTML = fresh.svg;
          sheet.querySelector('#qrUrl').textContent = fresh.url;
          refreshPng();
          toast('二维码已按新地址生成');
        }).catch(function (error) { toast(error.message); });
      };

      sheet.querySelector('#openUrl').onclick = function () { window.open(current.url, '_blank'); };
    }).catch(function (error) { toast(error.message); });
  }

  function openTableForm() {
    var html = '<h3>新增桌台</h3>' +
      '<div class="field"><label>桌号 *</label><input id="tableName" placeholder="如 9号桌"></div>' +
      '<div class="field"><label>座位数</label><input id="tableSeats" type="number" value="4" min="1"></div>' +
      '<button class="btn-block" id="saveTable">保存</button>';
    var sheet = openSheet(html);
    sheet.querySelector('#saveTable').onclick = function () {
      var name = (sheet.querySelector('#tableName').value || '').trim();
      if (!name) { toast('请填写桌号'); return; }
      api('/merchant/tables', {
        method: 'POST',
        body: { name: name, seats: parseInt(sheet.querySelector('#tableSeats').value || '4', 10) }
      }).then(function () { closeSheet(); toast('桌台已创建'); loadTables(); })
        .catch(function (error) { toast(error.message); });
    };
  }

  /* ---------------- 统计 ---------------- */
  function renderStats() {
    if (state.user && state.user.role !== 'manager') {
      shell('<div class="empty"><div class="ic">🔒</div><p>营业统计仅店长可查看</p></div>');
      return;
    }
    var s = state.summary || {};
    var html = '<div class="page"><div class="stat-grid">' +
      '<div class="stat"><div class="label">今日营收</div><div class="value">¥' + money(s.revenue) + '</div></div>' +
      '<div class="stat"><div class="label">今日订单</div><div class="value">' + (s.orderCount || 0) + '<small>单</small></div></div>' +
      '<div class="stat"><div class="label">客单价</div><div class="value">¥' + money(s.avgTicket) + '</div></div>' +
      '<div class="stat"><div class="label">已完成 / 已取消</div><div class="value">' + (s.completedCount || 0) + ' / ' + (s.cancelledCount || 0) + '</div></div>' +
      '</div>';

    html += '<div class="card"><div style="font-weight:700;font-size:14px;margin-bottom:8px">今日菜品 TOP</div>' + bars(state.topToday) + '</div>';
    html += '<div class="card"><div style="font-weight:700;font-size:14px;margin-bottom:8px">近 7 天菜品 TOP</div>' + bars(state.topWeek) + '</div>';

    var series = (state.revenue && state.revenue.series) || [];
    var max = Math.max.apply(null, series.map(function (item) { return item.revenue; }).concat([1]));
    html += '<div class="card"><div style="font-weight:700;font-size:14px;margin-bottom:8px">近 7 天营收</div>' +
      series.map(function (item) {
        return '<div class="bar-row"><span class="name">' + item.date.slice(5) + '</span>' +
          '<span class="bar"><i style="width:' + Math.round(item.revenue / max * 100) + '%"></i></span>' +
          '<span class="num">' + money(item.revenue) + '</span></div>';
      }).join('') + '</div>';
    html += '<p class="muted">口径：' + esc((s.caliber || '') ) + '</p></div>';
    shell(html);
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
        '<div class="field"><label>门店名称</label><input id="storeName" value="' + esc(store.name || '') + '"></div>' +
        '<div class="field"><label>门店公告</label><textarea id="storeAnnouncement">' + esc(store.announcement || '') + '</textarea></div>' +
        '<div class="field"><label>营业开始</label><input id="storeOpen" type="time" value="' + esc(store.openTime || '09:00') + '"></div>' +
        '<div class="field"><label>营业结束</label><input id="storeClose" type="time" value="' + esc(store.closeTime || '22:00') + '"></div>' +
        '<div class="field"><label>默认就餐人数</label><input id="storeDiners" type="number" min="1" max="20" value="' + (store.defaultDiners || 1) + '"></div>' +
        '<div class="field"><label>支付模式</label><select id="storePay">' +
          '<option value="offline"' + (store.paymentMode === 'offline' ? ' selected' : '') + '>线下收款（下单即待接单）</option>' +
          '<option value="online"' + (store.paymentMode === 'online' ? ' selected' : '') + '>在线支付（M2，下单进待支付）</option>' +
        '</select></div>' +
        '<button class="btn-block" id="saveStore">保存门店设置</button>' +
      '</div>' +
      '<div class="card muted">门店设置修改后，顾客端 10 秒内生效（接口每次请求实时读取）。</div></div>';
    shell(html);
    document.getElementById('saveStore').onclick = function () {
      api('/merchant/store', {
        method: 'PUT',
        body: {
          name: document.getElementById('storeName').value,
          announcement: document.getElementById('storeAnnouncement').value,
          openTime: document.getElementById('storeOpen').value,
          closeTime: document.getElementById('storeClose').value,
          defaultDiners: parseInt(document.getElementById('storeDiners').value || '1', 10),
          paymentMode: document.getElementById('storePay').value
        }
      }).then(function (data) {
        state.store = data;
        toast('已保存');
        render();
      }).catch(function (error) { toast(error.message); });
    };
  }

  /* ---------------- 弹层 ---------------- */
  var sheetNode = null;

  function openSheet(inner) {
    closeSheet();
    sheetNode = document.createElement('div');
    sheetNode.className = 'sheet';
    sheetNode.innerHTML = inner;
    document.body.appendChild(sheetNode);
    $mask.classList.add('show');
    requestAnimationFrame(function () { sheetNode.classList.add('show'); });
    $mask.onclick = closeSheet;
    return sheetNode;
  }

  function closeSheet() {
    if (!sheetNode) { return; }
    var node = sheetNode;
    node.classList.remove('show');
    $mask.classList.remove('show');
    sheetNode = null;
    setTimeout(function () { if (node.parentNode) { node.parentNode.removeChild(node); } }, 220);
  }

  /* ---------------- 数据加载 ---------------- */
  function loadStore() {
    return api('/merchant/store').then(function (data) { state.store = data; });
  }

  function refreshOrders() {
    var status = state.orderTab === 'pending_all' ? null : state.orderTab;
    var query = status ? ('?status=' + status) : '';
    if (state.orderTab === 'pending_all') { query = '?status=pending_accept'; }
    return api('/merchant/orders' + query).then(function (data) {
      state.orders = data.list || [];
      if (state.orderTab === 'pending_all') {
        return api('/merchant/orders?status=pending_pay').then(function (paid) {
          state.orders = (paid.list || []).concat(state.orders);
          return state.orders;
        });
      }
      return state.orders;
    });
  }

  function refreshCounts() {
    return api('/merchant/orders/summary').then(function (data) {
      state.counts = data;
      var pending = data.pendingTotal || 0;
      var pill = document.getElementById('pendingPill');
      if (pill) {
        pill.textContent = '待处理 ' + pending;
        pill.classList.toggle('alert', pending > 0);
      }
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
    return Promise.all([
      api('/merchant/stats/summary'),
      api('/merchant/stats/dishes/top?range=today&limit=10'),
      api('/merchant/stats/dishes/top?range=7d&limit=10'),
      api('/merchant/stats/revenue')
    ]).then(function (results) {
      state.summary = results[0];
      state.topToday = results[1].list || [];
      state.topWeek = results[2].list || [];
      state.revenue = results[3];
      if (state.view === 'stats') { renderStats(); }
    }).catch(function (error) {
      if (error.code === 4030) { shell('<div class="empty"><div class="ic">🔒</div><p>营业统计仅店长可查看</p></div>'); }
      else { toast(error.message); }
    });
  }

  function loadView() {
    if (state.view === 'orders') { refreshOrders().then(renderOrders).catch(function (error) { toast(error.message); }); refreshCounts().catch(function () {}); }
    else if (state.view === 'dishes') { loadDishes().catch(function (error) { toast(error.message); }); }
    else if (state.view === 'tables') { loadTables().catch(function (error) { toast(error.message); }); }
    else if (state.view === 'stats') { loadStats(); }
    else if (state.view === 'settings') { loadStore().then(renderSettings).catch(function (error) { toast(error.message); }); }
  }

  /* ---------------- 轮询（M1 主通道，ADR D5） ---------------- */
  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(tick, 5000);
    setTimeout(tick, 600);
  }

  function stopPolling() {
    if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  }

  function tick() {
    if (!state.token) { return; }
    api('/merchant/orders/events?since=' + state.cursor)
      .then(function (data) {
        if (data.firstPoll) { state.cursor = data.cursor; return; }
        var events = data.events || [];
        if (events.length) {
          state.cursor = data.cursor;
          var created = events.filter(function (item) { return item.type === 'order.created'; });
          var statusChanged = events.filter(function (item) { return item.type === 'order.status'; });
          if (created.length) { notifyNewOrder(created.length); }
          if (created.length || statusChanged.length) {
            if (state.view === 'orders') { refreshOrders().then(renderOrders).catch(function () {}); }
            refreshCounts().catch(function () {});
          }
        }
      })
      .catch(function () {});

    if (state.view === 'orders') {
      refreshOrders().then(function () { renderOrders(); }).catch(function () {});
      refreshCounts().catch(function () {});
    }
  }

  /* ---------------- 启动 ---------------- */
  function boot() {
    var stored = null;
    try { stored = localStorage.getItem(TOKEN_KEY); } catch (e) {}
    if (!stored) { renderLogin(''); return; }
    state.token = stored;
    api('/auth/merchant/me').then(function (data) {
      state.user = data.user;
      return loadStore();
    }).then(function () {
      return Promise.all([refreshCounts(), refreshOrders(), loadTables()]);
    }).then(function () {
      state.view = 'orders';
      render();
      startPolling();
    }).catch(function (error) {
      if (error.code === 4010 || error.code === 4011) { return; }
      toast(error.message);
      renderLogin(error.message);
    });
  }

  boot();
})();

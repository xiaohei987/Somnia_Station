/* Somnia Station · 顾客端扫码点餐 H5
 * 无构建、无框架：微信内置浏览器 / iOS Safari / Android Chrome 直接可用。
 * 对应 PRD：US-W001 ~ US-W008（US-W009 呼叫服务为 P1，已实现按钮与冷却）
 */
(function () {
  'use strict';

  var API = '/api/v1';
  var $app = document.getElementById('app');
  var $mask = document.getElementById('mask');
  var $toast = document.getElementById('toast');
  var tableCode = decodeURIComponent((location.pathname.split('/').pop() || '').replace(/\/$/, ''));
  var CART_TTL = 30 * 60 * 1000;   // US-W001：30 分钟内重复进入保留购物车

  var state = {
    store: null,
    table: null,
    token: null,
    categories: [],
    dishes: [],
    dishMap: {},
    cart: {},            // { dishId: qty }
    view: 'menu',
    keyword: '',
    activeCat: '',
    currentOrder: null,
    submitting: false,
    pollTimer: null
  };

  /* ---------------- 基础工具 ---------------- */
  function money(cents) { return (cents / 100).toFixed(2); }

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

  function vibrate(ms) {
    try { if (navigator.vibrate) { navigator.vibrate(ms || 12); } } catch (e) {}
  }

  function api(path, options) {
    options = options || {};
    var headers = { 'Content-Type': 'application/json' };
    if (state.token) { headers.Authorization = 'Bearer ' + state.token; }
    if (options.headers) { Object.keys(options.headers).forEach(function (k) { headers[k] = options.headers[k]; }); }
    return fetch(API + path, {
      method: options.method || 'GET',
      headers: headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
      cache: 'no-store'
    }).then(function (response) {
      return response.json().catch(function () { return { code: 5000, message: '网络异常，请稍后重试' }; });
    }).then(function (payload) {
      if (payload && payload.code === 0) { return payload.data; }
      var error = new Error((payload && payload.message) || '请求失败');
      error.code = payload ? payload.code : -1;
      throw error;
    });
  }

  function storageKey() { return 'somnia:cart:' + tableCode; }
  function sessionKey() { return 'somnia:session:' + tableCode; }

  function loadCart() {
    try {
      var raw = localStorage.getItem(storageKey());
      if (!raw) { return {}; }
      var data = JSON.parse(raw);
      if (!data || !data.at || Date.now() - data.at > CART_TTL) {
        localStorage.removeItem(storageKey());
        return {};
      }
      return data.items || {};
    } catch (e) { return {}; }
  }

  function saveCart() {
    try {
      var keys = Object.keys(state.cart).filter(function (k) { return state.cart[k] > 0; });
      if (!keys.length) { localStorage.removeItem(storageKey()); return; }
      var items = {};
      keys.forEach(function (k) { items[k] = state.cart[k]; });
      localStorage.setItem(storageKey(), JSON.stringify({ items: items, at: Date.now() }));
    } catch (e) {}
  }

  /* ---------------- 会话 ---------------- */
  function createSession(deviceInfo) {
    return api('/sessions', {
      method: 'POST',
      body: { tableCode: tableCode, deviceInfo: deviceInfo || { ua: navigator.userAgent.slice(0, 180) } }
    }).then(function (data) {
      state.token = data.tableToken;
      state.table = data.table;
      state.store = data.store;
      try { localStorage.setItem(sessionKey(), data.tableToken); } catch (e) {}
      return data;
    });
  }

  function ensureSession() {
    var cached = null;
    try { cached = localStorage.getItem(sessionKey()); } catch (e) {}
    if (cached) {
      state.token = cached;
      return Promise.resolve();
    }
    return createSession();
  }

  /* ---------------- 数据加载 ---------------- */
  function loadAll() {
    return ensureSession().then(function () {
      return api('/menu');
    }).then(function (data) {
      state.store = data.store;
      state.categories = data.categories || [];
      state.dishes = [];
      state.dishMap = {};
      state.categories.forEach(function (category) {
        (category.dishes || []).forEach(function (dish) {
          dish.categoryName = category.name;
          state.dishes.push(dish);
          state.dishMap[dish.id] = dish;
        });
      });
      if (!state.activeCat && state.categories.length) { state.activeCat = state.categories[0].id; }
      state.cart = loadCart();
    }).catch(function (error) {
      if (error.code === 4010 || error.code === 4011) {
        try { localStorage.removeItem(sessionKey()); } catch (e) {}
        state.token = null;
        return createSession().then(loadAll);
      }
      throw error;
    });
  }

  /* ---------------- 购物车计算 ---------------- */
  function cartLines() {
    return Object.keys(state.cart).map(function (id) { return state.dishMap[id]; })
      .filter(Boolean)
      .map(function (dish) { return { dish: dish, qty: state.cart[dish.id] }; })
      .filter(function (line) { return line.qty > 0; });
  }

  function cartCount() {
    return cartLines().reduce(function (sum, line) { return sum + line.qty; }, 0);
  }

  function cartTotal() {
    return cartLines().reduce(function (sum, line) { return sum + line.dish.price * line.qty; }, 0);
  }

  function changeQty(dish, delta) {
    if (dish.status !== 'on') { toast('该菜品已售罄'); return; }
    var next = (state.cart[dish.id] || 0) + delta;
    if (next < 0) { next = 0; }
    if (next > 99) { toast('单菜最多 99 份'); next = 99; }
    if (next === 0) { delete state.cart[dish.id]; } else { state.cart[dish.id] = next; }
    saveCart();
    vibrate(10);
    render();
  }

  /* ---------------- 渲染：外壳 ---------------- */
  function headerHtml() {
    var store = state.store || {};
    var table = state.table || {};
    var open = store.open !== false;
    return '' +
      '<div class="store-bar">' +
        '<div class="row"><h1>' + esc(store.name || '门店') + '</h1>' +
        '<span class="table-tag">' + esc(table.name || '') + '</span></div>' +
        (store.announcement ? '<div class="announcement"><span>' + esc(store.announcement) + '</span></div>' : '') +
      '</div>' +
      (open ? '' : '<div class="closed-tip">门店当前未营业（' + esc(store.openTime || '') + ' 起营业），可先浏览菜单</div>');
  }

  function render() {
    if (state.view === 'menu') { renderMenu(); }
    else if (state.view === 'confirm') { renderConfirm(); }
    else if (state.view === 'status') { renderStatus(); }
  }

  /* ---------------- 视图：菜单 ---------------- */
  function renderMenu() {
    var html = headerHtml();
    html += '<div class="menu-wrap">';

    // 分类栏
    html += '<div class="cat-rail" id="catRail">';
    state.categories.forEach(function (category) {
      html += '<button data-cat="' + category.id + '" class="' + (category.id === state.activeCat ? 'active' : '') + '">'
        + esc(category.name) + '</button>';
    });
    html += '</div>';

    // 菜品
    html += '<div class="dish-scroll" id="dishScroll">';
    html += '<div class="field" style="margin:10px 4px 4px"><input id="searchInput" type="search" placeholder="搜索菜品"' +
      ' value="' + esc(state.keyword) + '"></div>';
    var keyword = state.keyword.trim().toLowerCase();
    var shown = 0;
    state.categories.forEach(function (category) {
      var dishes = (category.dishes || []).filter(function (dish) {
        if (!keyword) { return true; }
        return dish.name.toLowerCase().indexOf(keyword) >= 0
          || (dish.description || '').toLowerCase().indexOf(keyword) >= 0;
      });
      if (!dishes.length) { return; }
      shown += dishes.length;
      html += '<div class="cat-title" id="cat-' + category.id + '">' + esc(category.name) + '</div>';
      dishes.forEach(function (dish) { html += dishHtml(dish); });
    });
    if (!shown) {
      html += '<div class="center" style="padding:50px 20px"><div class="emoji">🍽️</div>' +
        '<h2>没有找到相关菜品</h2><p>换个关键词试试</p></div>';
    }
    html += '<div style="height:20px"></div></div></div>';

    var count = cartCount();
    var total = cartTotal();
    html += '<div class="cart-bar ' + (count ? 'show' : '') + '" id="cartBar">' +
      '<div class="info" data-open-cart="1"><div class="badge">🛒<b>' + count + '</b></div>' +
      '<div><div class="sum">¥' + money(total) + '<small>共 ' + count + ' 件</small></div></div></div>' +
      '<button class="go" data-open-cart="1">结算</button></div>';

    $app.innerHTML = html;
    bindMenu();
  }

  function dishHtml(dish) {
    var qty = state.cart[dish.id] || 0;
    var soldOut = dish.status !== 'on';
    return '' +
      '<div class="dish ' + (soldOut ? 'soldout' : '') + '" data-dish="' + dish.id + '">' +
        '<div class="thumb">' + (dish.image
          ? '<img src="' + esc(dish.image) + '" alt="' + esc(dish.name) + '" loading="lazy">'
          : esc(dish.name.slice(0, 1))) + '</div>' +
        '<div class="body">' +
          '<div class="name">' + esc(dish.name) + '</div>' +
          '<div class="desc">' + esc(dish.description || '') + '</div>' +
          '<div class="sales">月销 ' + (dish.monthlySales || 0) + '</div>' +
          '<div class="bottom">' +
            '<div class="price"><small>¥</small>' + money(dish.price) + '</div>' +
            (soldOut
              ? '<span class="soldout-tag">售罄</span>'
              : (qty > 0
                ? stepperHtml(dish.id, qty)
                : '<div class="stepper"><button class="plus" data-plus="' + dish.id + '">+</button></div>')) +
          '</div>' +
        '</div></div>';
  }

  function stepperHtml(dishId, qty) {
    return '<div class="stepper"><button class="minus" data-minus="' + dishId + '">−</button>' +
      '<span class="qty">' + qty + '</span>' +
      '<button class="plus" data-plus="' + dishId + '">+</button></div>';
  }

  function bindMenu() {
    var search = document.getElementById('searchInput');
    var scroll = document.getElementById('dishScroll');
    var rail = document.getElementById('catRail');

    if (search) {
      var timer = null;
      search.addEventListener('input', function () {
        var value = search.value;
        clearTimeout(timer);
        timer = setTimeout(function () {
          state.keyword = value;
          renderMenu();
          var box = document.getElementById('searchInput');
          if (box) { box.focus(); box.setSelectionRange(value.length, value.length); }
        }, 220);
      });
    }

    if (rail) {
      rail.addEventListener('click', function (event) {
        var button = event.target.closest('button[data-cat]');
        if (!button) { return; }
        var id = button.getAttribute('data-cat');
        state.activeCat = id;
        Array.prototype.forEach.call(rail.querySelectorAll('button'), function (item) {
          item.classList.toggle('active', item.getAttribute('data-cat') === id);
        });
        var target = document.getElementById('cat-' + id);
        if (target && scroll) { scroll.scrollTo({ top: target.offsetTop - 4, behavior: 'smooth' }); }
      });
    }

    if (scroll) {
      scroll.addEventListener('scroll', function () {
        if (!rail) { return; }
        var buttons = Array.prototype.slice.call(rail.querySelectorAll('button'));
        var current = null;
        buttons.forEach(function (button) {
          var section = document.getElementById('cat-' + button.getAttribute('data-cat'));
          if (section && section.offsetTop - scroll.scrollTop <= 8) { current = button.getAttribute('data-cat'); }
        });
        if (current && current !== state.activeCat) {
          state.activeCat = current;
          buttons.forEach(function (button) {
            button.classList.toggle('active', button.getAttribute('data-cat') === current);
          });
        }
      }, { passive: true });
    }

    if (!$app.dataset.delegated) {
      $app.dataset.delegated = '1';
      $app.addEventListener('click', function (event) {
        if (state.view === 'menu') { onMenuClick(event); }
      });
    }
  }

  function onMenuClick(event) {
    var plus = event.target.closest('[data-plus]');
    if (plus) {
      var dish = state.dishMap[plus.getAttribute('data-plus')];
      if (dish) { changeQty(dish, 1); }
      return;
    }
    var minus = event.target.closest('[data-minus]');
    if (minus) {
      var dish2 = state.dishMap[minus.getAttribute('data-minus')];
      if (dish2) { changeQty(dish2, -1); }
      return;
    }
    var cartOpen = event.target.closest('[data-open-cart]');
    if (cartOpen) { openCartSheet(); return; }
    var row = event.target.closest('[data-dish]');
    if (row) {
      var dish3 = state.dishMap[row.getAttribute('data-dish')];
      if (dish3) { openDishSheet(dish3); }
    }
  }

  /* ---------------- 弹层：购物车 ---------------- */
  function openCartSheet() {
    var lines = cartLines();
    if (!lines.length) { toast('购物车还是空的'); return; }
    var html = '<div class="sheet-head"><h3>已选菜品</h3>' +
      '<button class="clear" id="clearCart">清空</button></div><div class="sheet-body">';
    lines.forEach(function (line) {
      html += '<div class="cart-row"><div class="n"><b>' + esc(line.dish.name) + '</b>' +
        '<span>¥' + money(line.dish.price) + ' × ' + line.qty + '</span>' +
        (line.dish.status !== 'on' ? '<span class="warn">已售罄，提交时会被拦截</span>' : '') +
        '</div>' + stepperHtml(line.dish.id, line.qty) + '</div>';
    });
    html += '</div><div class="sheet-foot"><div class="total">合计 <b>¥' + money(cartTotal()) + '</b></div>' +
      '<button class="btn-ghost" id="closeSheet">继续点</button>' +
      '<button class="btn-primary" id="toConfirm">去下单</button></div>';
    $app.insertAdjacentHTML('beforeend', '<div class="sheet" id="sheet">' + html + '</div>');
    $mask.classList.add('show');
    var sheet = document.getElementById('sheet');
    requestAnimationFrame(function () { sheet.classList.add('show'); });

    function close() {
      sheet.classList.remove('show');
      $mask.classList.remove('show');
      setTimeout(function () { if (sheet.parentNode) { sheet.parentNode.removeChild(sheet); } }, 240);
    }

    $mask.onclick = close;
    document.getElementById('closeSheet').onclick = close;
    document.getElementById('clearCart').onclick = function () {
      state.cart = {};
      saveCart();
      close();
      render();
      toast('已清空');
    };
    document.getElementById('toConfirm').onclick = function () { close(); state.view = 'confirm'; render(); };
    sheet.addEventListener('click', function (event) {
      var plus = event.target.closest('[data-plus]');
      if (plus) { changeQty(state.dishMap[plus.getAttribute('data-plus')], 1); close(); openCartSheet(); return; }
      var minus = event.target.closest('[data-minus]');
      if (minus) { changeQty(state.dishMap[minus.getAttribute('data-minus')], -1); close(); openCartSheet(); }
    });
  }

  function openDishSheet(dish) {
    var html = '<div class="sheet-head"><h3>' + esc(dish.name) + '</h3>' +
      '<button class="clear" id="closeSheet">关闭</button></div><div class="sheet-body">' +
      (dish.image ? '<img src="' + esc(dish.image) + '" style="border-radius:12px;margin:6px 0 12px">' : '') +
      '<div class="price" style="margin:4px 0 10px">¥' + money(dish.price) + '</div>' +
      '<p style="color:#6b7280;font-size:13.5px;margin:0 0 14px">' + esc(dish.description || '暂无描述') + '</p>' +
      '<div style="font-size:12.5px;color:#9aa1aa">月销 ' + (dish.monthlySales || 0) + ' 份</div>' +
      '</div><div class="sheet-foot"><div class="total">已选 <b>' + (state.cart[dish.id] || 0) + '</b> 份</div>' +
      (dish.status === 'on'
        ? '<button class="btn-primary" id="addDish">加入购物车</button>'
        : '<button class="btn-primary" disabled>已售罄</button>') + '</div>';
    $app.insertAdjacentHTML('beforeend', '<div class="sheet" id="sheet">' + html + '</div>');
    $mask.classList.add('show');
    var sheet = document.getElementById('sheet');
    requestAnimationFrame(function () { sheet.classList.add('show'); });
    function close() {
      sheet.classList.remove('show');
      $mask.classList.remove('show');
      setTimeout(function () { if (sheet.parentNode) { sheet.parentNode.removeChild(sheet); } }, 240);
    }
    $mask.onclick = close;
    document.getElementById('closeSheet').onclick = close;
    var add = document.getElementById('addDish');
    if (add) {
      add.onclick = function () {
        changeQty(dish, 1);
        close();
        toast('已加入购物车');
      };
    }
  }

  /* ---------------- 视图：确认下单 ---------------- */
  function renderConfirm() {
    var lines = cartLines();
    var html = headerHtml();
    html += '<div class="page">';
    html += '<div class="section"><h3>订单明细</h3>';
    if (!lines.length) {
      html += '<p style="color:#9aa1aa;font-size:13px;margin:0">购物车是空的</p>';
    }
    lines.forEach(function (line) {
      html += '<div class="kv"><span>' + esc(line.dish.name) + ' × ' + line.qty + '</span>' +
        '<b>¥' + money(line.dish.price * line.qty) + '</b></div>';
    });
    html += '</div>';

    html += '<div class="section"><h3>就餐人数</h3><div class="diner-picker" id="dinerPicker">';
    for (var i = 1; i <= 8; i += 1) {
      html += '<button data-diners="' + i + '" class="' + (i === (state.diners || (state.store && state.store.defaultDiners) || 2) ? 'active' : '') + '">' + i + ' 人</button>';
    }
    html += '</div></div>';

    html += '<div class="section"><h3>备注</h3><div class="field" style="margin:0">' +
      '<textarea id="orderNote" placeholder="口味偏好，如：不要香菜、微辣"></textarea></div></div>';

    html += '<div class="section"><div class="kv"><span>合计</span><b style="color:#e8422b;font-size:18px">¥' + money(cartTotal()) + '</b></div>' +
      '<p style="font-size:11.5px;color:#9aa1aa;margin:6px 0 0">下单后请到前台/店员处支付，支付后门店开始制作</p></div>';

    html += '<div class="actions"><button class="btn-ghost" id="backToMenu">继续点餐</button>' +
      '<button class="btn-primary" id="submitOrder"' + (lines.length ? '' : ' disabled') + '>提交订单</button></div>';
    html += '</div>';
    $app.innerHTML = html;

    document.getElementById('dinerPicker').addEventListener('click', function (event) {
      var button = event.target.closest('button[data-diners]');
      if (!button) { return; }
      state.diners = parseInt(button.getAttribute('data-diners'), 10);
      Array.prototype.forEach.call(document.querySelectorAll('#dinerPicker button'), function (item) {
        item.classList.toggle('active', item === button);
      });
    });
    document.getElementById('backToMenu').onclick = function () { state.view = 'menu'; render(); };
    document.getElementById('submitOrder').onclick = submitOrder;
  }

  function submitOrder() {
    if (state.submitting) { return; }
    var lines = cartLines();
    if (!lines.length) { toast('购物车是空的'); return; }
    var soldout = lines.filter(function (line) { return line.dish.status !== 'on'; });
    if (soldout.length) {
      toast('「' + soldout[0].dish.name + '」已售罄，请先移除');
      return;
    }
    state.submitting = true;
    var button = document.getElementById('submitOrder');
    if (button) { button.textContent = '提交中…'; button.disabled = true; }
    var note = (document.getElementById('orderNote') || {}).value || '';
    var clientOrderNo = 'c' + Date.now() + Math.floor(Math.random() * 1000);
    api('/orders', {
      method: 'POST',
      body: {
        items: lines.map(function (line) { return { dishId: line.dish.id, quantity: line.qty }; }),
        diners: state.diners || (state.store && state.store.defaultDiners) || 1,
        note: note,
        clientOrderNo: clientOrderNo
      }
    }).then(function (order) {
      state.cart = {};
      saveCart();
      state.submitting = false;
      state.currentOrder = order;
      state.view = 'status';
      render();
      startPolling();
    }).catch(function (error) {
      state.submitting = false;
      if (button) { button.textContent = '提交订单'; button.disabled = false; }
      toast(error.message || '下单失败，请重试');
      // 售罄等菜单变化：刷新菜单状态
      loadAll().then(render).catch(function () {});
    });
  }

  /* ---------------- 视图：订单状态 ---------------- */
  var STATUS_TEXT = {
    pending_pay: { title: '待支付', desc: '请到前台/店员处支付，支付后门店开始制作', icon: '💳' },
    pending_accept: { title: '待接单', desc: '订单已提交，等待门店接单', icon: '📨' },
    cooking: { title: '制作中', desc: '后厨正在制作，请稍候', icon: '🍳' },
    completed: { title: '已完成', desc: '祝您用餐愉快！', icon: '✅' },
    cancelled: { title: '已取消', desc: '订单已取消', icon: '⛔' }
  };

  function renderStatus() {
    var order = state.currentOrder;
    if (!order) {
      $app.innerHTML = '<div class="center"><div class="emoji">🤔</div><h2>还没有订单</h2>' +
        '<p>先去看看菜单吧</p><button class="btn-primary" id="goMenu">去点餐</button></div>';
      var go = document.getElementById('goMenu');
      if (go) { go.onclick = backToMenu; }
      return;
    }
    var meta = STATUS_TEXT[order.status] || STATUS_TEXT.pending_accept;
    var html = headerHtml();
    html += '<div class="page">';
    html += '<div class="status-hero"><div class="icon">' + meta.icon + '</div>' +
      '<h2>' + meta.title + '</h2>' +
      '<p>' + esc(order.status === 'cancelled' && order.rejectReason ? '原因：' + order.rejectReason : meta.desc) + '</p></div>';
    html += '<div class="order-no">订单号 ' + esc(order.no || order.orderId) + '</div>';

    html += '<div class="section"><h3>菜品</h3>';
    (order.items || []).forEach(function (item) {
      html += '<div class="kv"><span>' + esc(item.name) + ' × ' + item.quantity + (item.note ? '（' + esc(item.note) + '）' : '') + '</span>' +
        '<b>¥' + money(item.subtotal) + '</b></div>';
    });
    html += '<div class="kv" style="border-top:1px solid #eceef1;margin-top:6px;padding-top:10px">' +
      '<span>合计 · ' + (order.diners || 1) + ' 人</span><b style="color:#e8422b;font-size:17px">¥' + money(order.amount.total) + '</b></div>';
    if (order.note) {
      html += '<div style="font-size:12.5px;color:#6b7280;margin-top:6px">备注：' + esc(order.note) + '</div>';
    }
    html += '</div>';

    if ((order.timeline || []).length) {
      html += '<div class="section"><h3>进度</h3><div class="timeline">';
      order.timeline.forEach(function (item) {
        html += '<div class="tl-item done"><div class="dot"></div><div><div class="t">' +
          (STATUS_TEXT[item.to] ? STATUS_TEXT[item.to].title : item.to) + '</div>' +
          '<div class="time">' + esc(formatTime(item.at)) + (item.reason ? ' · ' + esc(item.reason) : '') + '</div></div></div>';
      });
      html += '</div></div>';
    }

    html += '<div class="actions">';
    if (order.status === 'pending_pay') {
      html += '<button class="btn-primary" id="mockPay">我已支付（演示）</button>';
    }
    if (order.status !== 'cancelled') {
      html += '<button class="btn-ghost" id="addMore">再点一些</button>';
    }
    html += '<button class="btn-ghost" id="callService">呼叫服务</button>';
    html += '</div>';
    html += '<p style="text-align:center;font-size:11.5px;color:#9aa1aa;margin-top:14px">页面每 4 秒自动刷新状态</p>';
    html += '</div>';
    $app.innerHTML = html;

    document.getElementById('addMore').onclick = backToMenu;
    document.getElementById('callService').onclick = callService;
    var pay = document.getElementById('mockPay');
    if (pay) {
      pay.onclick = function () {
        api('/orders/' + order.orderId + '/pay', { method: 'POST' })
          .then(function (updated) { state.currentOrder = updated; render(); })
          .catch(function (error) { toast(error.message); });
      };
    }
  }

  function formatTime(value) {
    if (!value) { return ''; }
    var date = new Date(value);
    if (isNaN(date.getTime())) { return value; }
    var pad = function (n) { return (n < 10 ? '0' : '') + n; };
    return pad(date.getHours()) + ':' + pad(date.getMinutes()) + ':' + pad(date.getSeconds());
  }

  function backToMenu() {
    state.view = 'menu';
    stopPolling();
    loadAll().then(render).catch(function (error) { toast(error.message); render(); });
  }

  function callService() {
    api('/service-calls', { method: 'POST', body: { kind: 'service' } })
      .then(function () { toast('已通知服务员，请稍候'); vibrate([20, 40, 20]); })
      .catch(function (error) { toast(error.message); });
  }

  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(function () {
      if (!state.currentOrder) { return; }
      api('/orders/' + state.currentOrder.orderId).then(function (order) {
        var changed = order.status !== state.currentOrder.status;
        state.currentOrder = order;
        if (state.view === 'status') { renderStatus(); }
        if (changed) { vibrate([15, 50, 15]); }
      }).catch(function (error) {
        if (error.code === 4010 || error.code === 4011) {
          try { localStorage.removeItem(sessionKey()); } catch (e) {}
          state.token = null;
          ensureSession().catch(function () {});
        }
      });
    }, 4000);
  }

  function stopPolling() {
    if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  }

  /* ---------------- 启动 ---------------- */
  function boot() {
    if (!tableCode || tableCode === 't') {
      showError('二维码无效', '没有识别到桌台信息，请重新扫描桌上的二维码');
      return;
    }
    Promise.all([
      api('/tables/' + encodeURIComponent(tableCode)),
      ensureSession().then(function () { return api('/menu'); })
    ]).then(function (results) {
      var tableInfo = results[0];
      var menu = results[1];
      state.table = tableInfo.table;
      state.store = menu.store || tableInfo.store;
      state.categories = menu.categories || [];
      state.dishes = [];
      state.dishMap = {};
      state.categories.forEach(function (category) {
        (category.dishes || []).forEach(function (dish) {
          state.dishes.push(dish);
          state.dishMap[dish.id] = dish;
        });
      });
      if (state.categories.length) { state.activeCat = state.categories[0].id; }
      state.cart = loadCart();
      render();
    }).catch(function (error) {
      if (error.code === 4041 || error.code === 404 || error.code === 1003) {
        showError('桌台不可用', error.message || '桌台码无效或已停用，请联系店员');
      } else if (error.code === 4011 || error.code === 4010) {
        try { localStorage.removeItem(sessionKey()); } catch (e) {}
        showError('会话已过期', '请重新扫描桌上的二维码');
      } else {
        showError('加载失败', error.message || '网络异常，请检查网络后重试');
      }
    });
  }

  function showError(title, message) {
    $app.innerHTML = '<div class="center"><div class="emoji">😕</div><h2>' + esc(title) + '</h2>' +
      '<p>' + esc(message) + '</p>' +
      '<button class="btn-primary" id="retry">重新加载</button></div>';
    document.getElementById('retry').onclick = function () {
      try { localStorage.removeItem(sessionKey()); } catch (e) {}
      location.reload();
    };
  }

  boot();
})();

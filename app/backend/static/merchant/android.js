/* Android 工作台。沿用 app.js 的数据、操作控件与事件绑定。 */
(function () {
  'use strict';

  const titles = {
    orders: '订单管理', dishes: '菜品管理', tables: '桌台管理', calls: '服务呼叫',
    stats: '营业统计', settings: '门店设置', test: '测试工具'
  };
  const mark = '<svg class="store-mark" viewBox="0 0 40 40" aria-hidden="true">' +
    '<rect width="40" height="40" rx="11" fill="currentColor"/>' +
    '<g fill="none" stroke="white" stroke-linecap="round" stroke-width="2.4">' +
    '<path d="M9 25h22M11 25a9 9 0 0 1 18 0M20 16v-3m-2 0h4M13 29h14"/></g></svg>';
  const navPaths = {
    orders: 'M5 3h14v18l-3.5-2-3.5 2-3.5-2L5 21zM9 8h6M9 12h4',
    dishes: 'M2 17h20M4 17a8 8 0 0 1 16 0M12 9V6m-2 0h4M6 20h12',
    tables: 'M4 8h16l2 7H2zM5 15v5m14-5v5M8 8V4h8v4',
    calls: 'M4 17h16l-2-3V9a6 6 0 1 0-12 0v5zM10 20q2 2 4 0',
    stats: 'M4 20h16M6 16v-5m6 5V4m6 12V8',
    settings: 'M4 7h4m5 0h7M4 17h7m5 0h4M13 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M16 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0'
  };
  function navIcon(tab) {
    return navPaths[tab.key] ? '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round"><path d="' +
      navPaths[tab.key] + '"/></svg>' : tab.ic;
  }

  const node = (tag, name) => {
    const el = document.createElement(tag);
    el.className = name;
    return el;
  };

  function login(fields) {
    return '<main class="login welcome"><header class="kitchen"><div class="wordmark">' + mark +
      'Somnia Station</div><h1>商家工作台</h1></header>' +
      '<section class="sign-in"><h2>账号登录</h2>' + fields +
      '<aside class="demo"><div>店长演示 <b>manager / manager123</b></div>' +
      '<div>测试环境 <b>test / test123?</b></div></aside>' +
      '<p class="signin-note">更换访问地址或端口、清除浏览器数据后需要重新登录。</p></section></main>';
  }

  function navigation(tabs, state) {
    return '<nav class="tabbar" aria-label="主导航">' + tabs.map(tab => {
      const active = tab.key === state.view;
      const calls = tab.key === 'calls';
      const count = calls ? Object.keys(state.callIds || {}).length : state.counts.pending_accept || 0;
      const badge = calls || tab.key === 'orders'
        ? '<b class="dot" data-' + (calls ? 'call' : 'order') + '-badge' + (count ? '' : ' hidden') + '>' + count + '</b>' : '';
      return '<button data-view="' + tab.key + '" aria-current="' + (active ? 'page' : 'false') + '">' +
        navIcon(tab) + '<span>' + tab.label + '</span>' + badge + '</button>';
    }).join('') + '</nav>';
  }

  function syncCounts(counts) {
    document.querySelectorAll('[data-metric]').forEach(metric => {
      metric.textContent = counts[metric.dataset.metric] || 0;
    });
  }

  function orders(page, head, state) {
    head.append(page.querySelector('#refreshOrders'));
    const filters = page.querySelector('#orderSeg');
    const range = node('span', 'order-range');
    range.textContent = '今天与昨天';
    head.querySelector('h2').append(range);
    filters.setAttribute('aria-label', '近两天订单状态');
    syncCounts(state.counts);
    const active = filters.querySelector('.active');
    if (active) filters.scrollLeft = active.offsetLeft - filters.offsetLeft - 16;
    page.querySelector('.orders-hint').remove();
    const empty = page.querySelector('.empty .ic');
    if (empty) {
      empty.innerHTML = '<svg viewBox="0 0 120 88" fill="none" aria-hidden="true">' +
        '<ellipse cx="60" cy="78" rx="48" ry="5" fill="#e1e3e5"/>' +
        '<path d="M18 43l8-15h68l8 15v28q0 6-6 6H24q-6 0-6-6z" fill="#c0c5c8"/>' +
        '<rect x="18" y="41" width="84" height="35" rx="6" fill="#697475"/>' +
        '<path d="M28 58h64" stroke="#293536" stroke-width="6" stroke-linecap="round"/>' +
        '<path d="M34 58V8l6 4 7-4 7 4 6-4 6 4 7-4 7 4 6-4v50" fill="white" stroke="#d9dede"/>' +
        '<path d="M44 24h32m-32 9h22m-22 9h12" stroke="#d4d9da" stroke-width="4" stroke-linecap="round"/>' +
        '<circle cx="90" cy="68" r="2.5" fill="#87f3bc"/></svg>';
    }
    page.querySelectorAll('.order-card').forEach(ticket => {
      const title = ticket.querySelector('.card-head');
      const meta = ticket.querySelector('.order-meta');
      title.after(meta);
      const amount = ticket.querySelector('.amount');
      title.append(amount);
      meta.prepend(title.querySelector('.tag'));
      const footer = ticket.querySelector('.order-footer');
      footer.prepend(meta.querySelector('.order-details'));
    });
  }

  function dishes(page, head) {
    const add = page.querySelector('#addDishBtn');
    if (add) head.append(add);
    const filters = page.querySelector('.dish-filters');
    filters.after(page.querySelector('.module-toolbar'));
    page.querySelectorAll('.dish-category').forEach(section => {
      const grid = node('div', 'catalog');
      section.querySelectorAll('.dish-row').forEach(row => {
        const info = row.querySelector('.info');
        info.prepend(row.querySelector('.dish-thumb'));
        row.querySelectorAll('[data-set]').forEach(button => {
          button.setAttribute('aria-pressed', String(button.classList.contains(button.dataset.set)));
        });
        grid.append(row);
      });
      section.append(grid);
    });
  }

  function tables(page, head) {
    head.append(page.querySelector('#addTableBtn'));
    const summary = page.querySelector('.table-summary');
    const totals = summary.querySelectorAll('strong');
    const occupied = parseInt(totals[1].textContent, 10);
    const total = parseInt(totals[2].textContent, 10);
    const dial = node('div', 'dial');
    dial.style.setProperty('--used', (total ? occupied / total * 360 : 0) + 'deg');
    dial.setAttribute('aria-hidden', 'true');
    dial.append(summary.lastElementChild);
    summary.prepend(dial);
    page.querySelectorAll('.table-card').forEach(card => {
      const header = card.querySelector('.table-card-head');
      header.prepend(card.querySelector('.table-visual'));
      const details = card.querySelector('.table-details');
      details.append(card.querySelector('.table-enabled'));
      const actions = card.querySelector('.acts');
      const manage = node('div', 'table-management');
      manage.append(...actions.querySelectorAll('[data-release],[data-edit-table],[data-del-table]'));
      actions.after(manage);
    });
  }

  function stats(page) {
    const grid = page.querySelector('.stat-grid');
    if (!grid) return;
    const hero = node('section', 'revenue');
    grid.before(hero);
    hero.append(grid.firstElementChild, grid);
    const ranks = node('section', 'rankings');
    const today = hero.nextElementSibling;
    const week = today.nextElementSibling;
    hero.after(ranks);
    ranks.append(today, week);
  }

  function settings(page) {
    const links = node('nav', 'settings-index');
    links.setAttribute('aria-label', '设置分组');
    page.querySelectorAll('.settings-card').forEach((section, index) => {
      if (!index || (section.id === 'appUpdateCard' &&
          !(window.SomniaApp && typeof window.SomniaApp.checkUpdate === 'function'))) return;
      const link = node('button', 'jump');
      const title = section.querySelector('h3');
      link.innerHTML = title.innerHTML;
      link.onclick = () => {
        title.tabIndex = -1;
        title.focus({preventScroll:true});
        section.scrollIntoView({block:'start'});
      };
      links.append(link);
    });
    page.querySelector('.settings-card').after(links);
  }

  function shell(root, content, tabs, state, esc) {
    const tester = state.user && state.user.isTester;
    const pending = state.counts.pending_accept || 0;
    const name = state.user && state.user.displayName;
    const role = tester ? '测试员' : '商家';
    const identity = [name, name !== role && role, tester && '测试环境'].filter(Boolean).join(' · ');
    const status = !state.store || state.storeError ? '' : state.store.open
      ? '<small class="business open">营业中</small>' : '<small class="business">休息中</small>';
    root.innerHTML = '<header class="topbar">' + mark + '<div class="identity"><strong>' +
      esc(state.store ? state.store.name : '门店') + '</strong>' + status + '<span>' +
      esc(identity) +
      '</span></div><button id="pendingPill" class="' + (pending ? 'alert' : '') + '">待接单 ' + pending +
      '</button><button id="logoutBtn">退出</button></header>' + content + navigation(tabs, state);
    const page = root.querySelector('.page');
    page.classList.add(state.view + '-page');
    page.setAttribute('role', 'main');
    const head = node('div', 'page-heading');
    head.innerHTML = '<h2>' + titles[state.view] + '</h2>';
    page.prepend(head);
    switch (state.view) {
      case 'orders': orders(page, head, state); break;
      case 'dishes': dishes(page, head); break;
      case 'tables': tables(page, head); break;
      case 'calls': {
        const tools = page.querySelector('.calls-toolbar');
        tools.after(page.querySelector('#listenerHint'));
        page.querySelectorAll('.call-card').forEach(card => {
          const summary = card.querySelector('.call-summary');
          summary.after(summary.querySelector('.call-meta'));
        });
        break;
      }
      case 'stats': stats(page); break;
      case 'settings': settings(page); break;
      case 'test': {
        const intro = page.querySelector('.test-intro');
        head.append(intro.querySelector('.test-intro-label'));
        intro.querySelector('h2').remove();
        break;
      }
    }
    return head;
  }

  window.StationLayout = { login, shell, syncCounts };
})();

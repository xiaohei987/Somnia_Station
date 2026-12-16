/* Somnia Station · PWA 支持
 * - 注册 Service Worker（弱网/断网可打开页面壳）
 * - 安卓/桌面 Chrome：监听 beforeinstallprompt，显示「安装到桌面」按钮
 * - iOS Safari：提示「分享 → 添加到主屏幕」
 * 用法：<script src="/static/pwa.js" data-mode="merchant|" defer></script>
 */
(function () {
  'use strict';
  var script = document.currentScript;
  var mode = (script && script.getAttribute('data-mode')) || '';
  var standalone = window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;

  // Android 商家 App 壳内不注册 SW：壳内页面走自签锁定 HTTPS（证书错误放行），系统会按
  // 不安全上下文拒绝 SW 注册并触发下面的失败横幅；原生容器也用不到离线页面壳。
  var isAppShell = /SomniaStationApp\//.test(navigator.userAgent);

  if ('serviceWorker' in navigator && !isAppShell) {
    function showUpdateFailure() {
      var notice = document.getElementById('pwaUpdateStatus');
      if (!notice) {
        notice = document.createElement('div');
        notice.id = 'pwaUpdateStatus';
        notice.setAttribute('role', 'status');
        notice.style.cssText = 'margin:8px 12px;background:#fff3df;color:#583600;padding:12px;border:1px solid #b86a12;border-radius:8px';
        document.body.insertBefore(notice, document.body.firstChild);
      }
      notice.textContent = '页面资源更新未完成，请检查网络并重新打开；如有旧版本将继续使用。';
    }
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js').then(function (registration) {
        function watchInstall() {
          var worker = registration.installing;
          if (worker) worker.addEventListener('statechange', function () {
            if (worker.state === 'redundant') { showUpdateFailure(); }
          });
        }
        registration.addEventListener('updatefound', watchInstall);
        watchInstall();
      }).catch(showUpdateFailure);
    });
  }

  function makeButton(label, onClick) {
    var button = document.createElement('button');
    button.textContent = label;
    button.setAttribute('id', 'pwaInstallBtn');
    button.style.cssText = [
      'position:fixed', 'right:12px', 'bottom:calc(76px + env(safe-area-inset-bottom, 0px))',
      'z-index:60', 'background:#1f2329', 'color:#fff', 'border:0', 'border-radius:999px',
      'padding:10px 16px', 'font-size:13px', 'font-family:inherit', 'box-shadow:0 6px 18px rgba(0,0,0,.22)',
      'cursor:pointer', 'display:flex', 'align-items:center', 'gap:6px'
    ].join(';');
    button.onclick = onClick;
    document.body.appendChild(button);
    return button;
  }

  var deferredPrompt = null;
  window.addEventListener('beforeinstallprompt', function (event) {
    event.preventDefault();
    deferredPrompt = event;
    if (standalone) { return; }
    var button = makeButton('📲 安装到桌面', function () {
      if (!deferredPrompt) { return; }
      deferredPrompt.prompt();
      deferredPrompt.userChoice.then(function () {
        deferredPrompt = null;
        if (button && button.parentNode) { button.parentNode.removeChild(button); }
      });
    });
    window.addEventListener('appinstalled', function () {
      if (button && button.parentNode) { button.parentNode.removeChild(button); }
    });
  });

  // iOS 没有 beforeinstallprompt：给一次性提示条
  var isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent);
  if (mode === 'merchant' && isIOS && !standalone) {
    var KEY = 'somnia:pwa-tip-shown';
    var shown = false;
    try { shown = localStorage.getItem(KEY) === '1'; } catch (e) {}
    if (!shown) {
      window.setTimeout(function () {
        var bar = document.createElement('div');
        bar.style.cssText = [
          'position:fixed', 'left:12px', 'right:12px', 'bottom:calc(76px + env(safe-area-inset-bottom, 0px))',
          'z-index:60', 'background:#1f2329', 'color:#fff', 'border-radius:12px', 'padding:11px 13px',
          'font-size:12.5px', 'line-height:1.6', 'box-shadow:0 6px 18px rgba(0,0,0,.22)'
        ].join(';');
        bar.innerHTML = '把工作台装到桌面：点底部分享 <b>􀈂</b> → 「添加到主屏幕」，下次点图标直接进 ⚡' +
          '<span style="float:right;opacity:.6;padding-left:8px" id="pwaTipClose">知道了</span>';
        document.body.appendChild(bar);
        try { localStorage.setItem(KEY, '1'); } catch (e) {}
        bar.addEventListener('click', function (event) {
          if (event.target.id === 'pwaTipClose') { bar.parentNode.removeChild(bar); }
        });
      }, 2500);
    }
  }
})();

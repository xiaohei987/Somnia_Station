package com.somnia.station;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.WindowManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.provider.Settings;
import org.json.JSONObject;
import android.widget.Toast;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Somnia Station 手机端（店员/店长工作台外壳）。
 *
 * 打开 App 一律直接加载工作台登录页，地址按「启动意图/深链 → 已保存 → 构建默认」取值；
 * 任何情况下不出现手动填地址界面，连接失败用「重试 / 自动发现」兜底。
 * 页面本体是后端同进程托管的 /m/ 工作台，所以无需在 App 里重复实现业务。
 */
public class MainActivity extends Activity {

    private static final String PREFS = "somnia";
    private static final String KEY_BASE = "server_base";
    private static final String DISCOVERY_MAGIC = "SOMNIA_STATION_DISCOVER";
    private static final int DISCOVERY_PORT = 8123;
    private static final int REQ_FILE = 1001;

    private WebView web;
    private SharedPreferences prefs;
    private String pendingFileLabel = "";
    private ValueCallback<Uri[]> fileCallback;
    private boolean listenerEnablePending;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String fromIntent = readBaseFromIntent(getIntent());
        if (fromIntent != null) {
            prefs.edit().putString(KEY_BASE, fromIntent).apply();
        }
        String saved = fromIntent != null ? fromIntent : prefs.getString(KEY_BASE, null);
        if (saved == null || saved.isEmpty()) {
            saved = getString(R.string.default_server_base);
            prefs.edit().putString(KEY_BASE, saved).apply();
        }
        openWeb(saved);
    }

    private boolean notificationAccessGranted() {
        android.content.ComponentName component = new android.content.ComponentName(this, PaymentNotificationService.class);
        if (android.os.Build.VERSION.SDK_INT >= 27) {
            android.app.NotificationManager manager = (android.app.NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            return manager != null && manager.isNotificationListenerAccessGranted(component);
        }
        String enabled = Settings.Secure.getString(getContentResolver(), "enabled_notification_listeners");
        return enabled != null && enabled.contains(getPackageName() + "/");
    }

    private void showNotificationPermissionPrompt() {
        new AlertDialog.Builder(this).setTitle("开启收款通知监听")
                .setMessage("开启后，系统会允许本应用读取通知。本功能仅处理支持的微信和支付宝收款通知；你可以随时在系统设置中关闭。")
                .setPositiveButton("前往开启", new android.content.DialogInterface.OnClickListener() {
                    @Override public void onClick(android.content.DialogInterface dialog, int which) {
                        try { startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)); }
                        catch (Exception ignored) { Toast.makeText(MainActivity.this, "请在系统设置中开启通知读取权限", Toast.LENGTH_LONG).show(); }
                    }
                }).setNegativeButton("稍后再说", new android.content.DialogInterface.OnClickListener() {
                    @Override public void onClick(android.content.DialogInterface dialog, int which) {
                        listenerEnablePending = false; sendListenerStatus();
                    }
                }).setOnCancelListener(new android.content.DialogInterface.OnCancelListener() {
                    @Override public void onCancel(android.content.DialogInterface dialog) { listenerEnablePending = false; }
                }).show();
    }

    /** 支持 somnia://open?base=http://192.168.1.10:8000 以及 extra "base"。 */
    private String readBaseFromIntent(Intent intent) {
        if (intent == null) {
            return null;
        }
        String extra = intent.getStringExtra("base");
        if (extra != null && !extra.trim().isEmpty()) {
            return normalize(extra);
        }
        Uri data = intent.getData();
        if (data == null) {
            return null;
        }
        String value = data.getQueryParameter("base");
        if (value == null || value.trim().isEmpty()) {
            if (data.getHost() != null && data.getHost().length() > 3) {
                value = "http://" + data.getHost();
            }
        }
        return value == null ? null : normalize(value);
    }

    private String normalize(String raw) {
        String text = raw == null ? "" : raw.trim();
        if (text.isEmpty()) {
            return null;
        }
        if (!text.startsWith("http://") && !text.startsWith("https://")) {
            text = "http://" + text;
        }
        while (text.endsWith("/")) {
            text = text.substring(0, text.length() - 1);
        }
        if (text.endsWith("/m")) {
            text = text.substring(0, text.length() - 2);
        }
        if (text.length() <= 7 || text.indexOf(" ") >= 0) {
            return null;
        }
        return text;
    }

    // ---------------- WebView ----------------
    private void openWeb(String base) {
        if (web == null) {
            // 仅 debug 包开启 WebView 调试（便于用 chrome://inspect / CDP 自动化测试）
            if ((getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                WebView.setWebContentsDebuggingEnabled(true);
            }
            web = new WebView(this);
            WebSettings settings = web.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setDatabaseEnabled(true);
            settings.setLoadWithOverviewMode(true);
            settings.setUseWideViewPort(true);
            settings.setSupportZoom(false);
            settings.setBuiltInZoomControls(false);
            settings.setMediaPlaybackRequiresUserGesture(false);
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            settings.setCacheMode(WebSettings.LOAD_DEFAULT);
            settings.setUserAgentString(settings.getUserAgentString() + " SomniaStationApp/1.0");

            web.setWebViewClient(new WebViewClient() {
                @Override
                public boolean shouldOverrideUrlLoading(WebView view, String url) {
                    return handleWebNavigation(view, url);
                }

                @Override
                public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    if (!request.isForMainFrame()) return true;
                    return handleWebNavigation(view, request.getUrl().toString());
                }

                @Override
                public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                    if (request != null && request.isForMainFrame()) {
                        showOfflineDialog();
                    }
                }
            });

            web.setWebChromeClient(new WebChromeClient() {
                // 工作台的「接单 / 出餐完成」用了 window.confirm，必须接管，否则点了没反应
                @Override
                public boolean onJsConfirm(WebView view, String url, String message,
                                           final android.webkit.JsResult result) {
                    new AlertDialog.Builder(MainActivity.this)
                            .setTitle("确认")
                            .setMessage(message)
                            .setPositiveButton("确定", new android.content.DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(android.content.DialogInterface dialog, int which) {
                                    result.confirm();
                                }
                            })
                            .setNegativeButton("取消", new android.content.DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(android.content.DialogInterface dialog, int which) {
                                    result.cancel();
                                }
                            })
                            .setCancelable(false)
                            .show();
                    return true;
                }

                @Override
                public boolean onJsAlert(WebView view, String url, String message,
                                         final android.webkit.JsResult result) {
                    new AlertDialog.Builder(MainActivity.this)
                            .setTitle("提示")
                            .setMessage(message)
                            .setPositiveButton("知道了", new android.content.DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(android.content.DialogInterface dialog, int which) {
                                    result.confirm();
                                }
                            })
                            .setCancelable(false)
                            .show();
                    return true;
                }

                // 菜品图片上传
                @Override
                public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                 FileChooserParams params) {
                    if (fileCallback != null) {
                        fileCallback.onReceiveValue(null);
                    }
                    fileCallback = callback;
                    try {
                        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
                        intent.addCategory(Intent.CATEGORY_OPENABLE);
                        intent.setType("image/*");
                        startActivityForResult(Intent.createChooser(intent, "选择菜品图片"), REQ_FILE);
                        return true;
                    } catch (Exception error) {
                        fileCallback = null;
                        Toast.makeText(MainActivity.this, "无法打开相册", Toast.LENGTH_SHORT).show();
                        return false;
                    }
                }
            });
            getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            setContentView(web);
        }
        web.loadUrl(base + "/m/");
    }

    /** Listener commands contain no credentials and are accepted only from the configured HTTPS workbench. */
    private boolean handleWebNavigation(WebView view, String url) {
        if (url.startsWith("somnia://listener-")) {
            if (!isTrustedMerchantPage(view.getUrl()) || !ListenerHttp.validBase(prefs.getString(KEY_BASE, ""))) return true;
            if ("somnia://listener-status".equals(url)) sendListenerStatus();
            // F-M014：桌台结算抽屉打开时经 listener-start 自动拉起，与呼叫页开关同机制。
            else if ("somnia://listener-enable".equals(url) || "somnia://listener-start".equals(url)) prepareListener();
            else if ("somnia://listener-disable".equals(url)) disableListener();
            else if ("somnia://listener-commit".equals(url)) commitListener();
            else if ("somnia://listener-review".equals(url)) showListenerReview(new ListenerCredentials(this));
            return true;
        }
        return !url.startsWith("http://") && !url.startsWith("https://");
    }

    private void sendListenerStatus() {
        if (web == null || !isTrustedMerchantPage(web.getUrl())) return;
        ListenerCredentials saved = new ListenerCredentials(this);
        JSONObject value = new JSONObject();
        try {
            boolean enabled = !saved.token().isEmpty() && saved.base().equals(prefs.getString(KEY_BASE, ""));
            value.put("enabled", enabled);
            value.put("deviceId", enabled ? saved.deviceId() : "");
            value.put("permission", notificationAccessGranted());
            value.put("connected", PaymentNotificationService.isConnected());
            value.put("review", saved.review());
        } catch (Exception ignored) { return; }
        web.evaluateJavascript("window.somniaListenerNative && window.somniaListenerNative(" + value.toString() + ")", null);
    }

    private void prepareListener() {
        if (!notificationAccessGranted()) { listenerEnablePending = true; showNotificationPermissionPrompt(); return; }
        listenerEnablePending = false;
        if (!PaymentNotificationService.isConnected()) {
            Toast.makeText(this, "系统监听尚未连接，请检查通知权限和后台运行限制", Toast.LENGTH_LONG).show();
            sendListenerStatus(); return;
        }
        final ListenerCredentials saved = new ListenerCredentials(this);
        if (saved.review()) { showListenerReview(saved); return; }
        ListenerQueue queue = new ListenerQueue(this);
        final StringBuilder clues = new StringBuilder();
        try (android.database.Cursor c = queue.getReadableDatabase().rawQuery("SELECT event_id,channel,cents FROM queue ORDER BY rowid LIMIT 50", null)) {
            while (c.moveToNext()) clues.append(c.getInt(1) == 1 ? "微信 " : "支付宝 ")
                    .append(String.format(java.util.Locale.US, "%.2f", c.getLong(2) / 100.0))
                    .append(" 元 事件 ").append(c.getString(0)).append("\n");
        } finally { queue.close(); }
        if (clues.length() > 0) {
            new AlertDialog.Builder(this).setTitle("有未上报的收款线索")
                    .setMessage("请先对照实际收款账户、Vmq 与结算记录人工核对；确认后可清除本机队列，再次开启监听。\n\n" + clues)
                    .setNegativeButton("返回核对", null).setPositiveButton("已核对，清除本机队列", new android.content.DialogInterface.OnClickListener() {
                        @Override public void onClick(android.content.DialogInterface d, int w) {
                            ListenerQueue q = new ListenerQueue(MainActivity.this);
                            try { q.clearAll(); } finally { q.close(); }
                            saved.clearReview(); sendListenerStatus();
                        }
                    }).show();
            return;
        }
        web.evaluateJavascript("window.somniaListenerAuthorize && window.somniaListenerAuthorize()", null);
    }

    private void commitListener() {
        final String origin = prefs.getString(KEY_BASE, "");
        web.evaluateJavascript("window.somniaTakeListenerAuthorization ? window.somniaTakeListenerAuthorization() : null", new ValueCallback<String>() {
            @Override public void onReceiveValue(String value) {
                try {
                    JSONObject result = new JSONObject(value);
                    String token = result.getString("deviceToken"), id = result.getString("deviceId");
                    if (!token.matches("[A-Za-z0-9_-]{43}") || !id.matches("[0-9a-f]{32}") || !notificationAccessGranted()
                            || !origin.equals(prefs.getString(KEY_BASE, "")) || web == null || !isTrustedMerchantPage(web.getUrl())) throw new IllegalStateException();
                    new ListenerCredentials(MainActivity.this).save(origin, token, id);
                    PaymentNotificationService.syncNow();
                } catch (Exception error) { Toast.makeText(MainActivity.this, "设备授权失败，请重新开启", Toast.LENGTH_LONG).show(); }
                sendListenerStatus();
            }
        });
    }

    private void disableListener() {
        final ListenerCredentials saved = new ListenerCredentials(this);
        final String base = saved.base(), token = saved.token();
        saved.clear();
        new Thread(new Runnable() { @Override public void run() {
            try { if (!token.isEmpty()) ListenerHttp.post(base, "/payment-listener/disconnect", token, new JSONObject()); }
            catch (Exception ignored) { }
        }}).start();
        sendListenerStatus();
    }

    private boolean isTrustedMerchantPage(String pageUrl) {
        try {
            Uri base = Uri.parse(prefs.getString(KEY_BASE, ""));
            Uri page = Uri.parse(pageUrl == null ? "" : pageUrl);
            String scheme = base.getScheme();
            String path = page.getPath();
            if (scheme == null || base.getHost() == null || base.getUserInfo() != null || page.getUserInfo() != null || path == null) return false;
            if (!"http".equalsIgnoreCase(scheme) && !"https".equalsIgnoreCase(scheme)) return false;
            if (!scheme.equalsIgnoreCase(page.getScheme()) || !base.getHost().equalsIgnoreCase(page.getHost())) return false;
            int basePort = base.getPort() == -1 ? ("https".equalsIgnoreCase(scheme) ? 443 : 80) : base.getPort();
            int pagePort = page.getPort() == -1 ? ("https".equalsIgnoreCase(scheme) ? 443 : 80) : page.getPort();
            return basePort == pagePort && (path.equals("/m") || path.startsWith("/m/") || path.startsWith("/_workbench_v19/m/"));
        } catch (Exception ignored) { return false; }
    }

    private void showListenerReview(final ListenerCredentials saved) {
        new AlertDialog.Builder(this).setTitle("恢复上传")
                .setMessage("请先对照微信、支付宝、Vmq 和结算记录，确认允许恢复自动上传。")
                .setNegativeButton("稍后处理", null)
                .setPositiveButton("已核对，恢复上传", new android.content.DialogInterface.OnClickListener() {
                    @Override public void onClick(android.content.DialogInterface dialog, int which) {
                        saved.clearReview(); PaymentNotificationService.syncNow(); sendListenerStatus();
                    }
                }).show();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_FILE) {
            Uri[] result = null;
            if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                result = new Uri[]{data.getData()};
            }
            if (fileCallback != null) {
                fileCallback.onReceiveValue(result);
                fileCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    /** 连接失败兜底：只提供「重试」和「自动发现」，全程无手动输入地址的入口。 */
    private void showOfflineDialog() {
        new AlertDialog.Builder(this)
                .setTitle("连不上门店")
                .setMessage("无法打开工作台页面。请检查：\n1. 门店电脑上的 Somnia Station 是否在运行\n2. 手机与电脑是否连同一 Wi-Fi\n\n也可以点「自动发现」搜索同一 Wi-Fi 下的门店电脑。")
                .setPositiveButton("重试", new android.content.DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(android.content.DialogInterface dialog, int which) {
                        String base = prefs.getString(KEY_BASE, null);
                        if (base != null) {
                            if (web != null) {
                                web.reload();
                            } else {
                                openWeb(base);
                            }
                        }
                    }
                })
                .setNegativeButton("自动发现", new android.content.DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(android.content.DialogInterface dialog, int which) {
                        autoDiscoverAndReconnect();
                    }
                })
                .show();
    }

    /** UDP 广播发现门店电脑：发现成功即自动保存地址并重连；失败给出网络排查提示，不提供手动输入。 */
    private void autoDiscoverAndReconnect() {
        Toast.makeText(this, "正在搜索同一 Wi-Fi 下的门店电脑…", Toast.LENGTH_SHORT).show();
        discoverServerAsync(new DiscoveryCallback() {
            @Override
            public void onFound(String base) {
                prefs.edit().putString(KEY_BASE, base).apply();
                Toast.makeText(MainActivity.this, "已找到：" + base + "，正在连接", Toast.LENGTH_SHORT).show();
                openWeb(base);
            }

            @Override
            public void onFailed() {
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("没有发现门店电脑")
                        .setMessage("请排查网络后重试：\n1. 门店电脑已启动，Somnia Station 正在运行\n2. 手机与电脑连接同一 Wi-Fi（路由器的 AP 隔离会拦截）\n3. 电脑防火墙已放行 8000 端口和 UDP 8123 发现端口\n\n更换部署地址由部署方重新构建 APK 或通过 somnia:// 深链传入；更换地址或端口后需要重新登录。")
                        .setNegativeButton("知道了", null)
                        .setPositiveButton("再试一次", new android.content.DialogInterface.OnClickListener() {
                            @Override
                            public void onClick(android.content.DialogInterface dialog, int which) {
                                autoDiscoverAndReconnect();
                            }
                        })
                        .show();
            }
        });
    }

    // ---------------- 地址自动发现 ----------------
    interface DiscoveryCallback {
        void onFound(String base);

        void onFailed();
    }

    private void discoverServerAsync(final DiscoveryCallback callback) {
        final AtomicBoolean done = new AtomicBoolean(false);
        new Thread(new Runnable() {
            @Override
            public void run() {
                String found = null;
                DatagramSocket socket = null;
                try {
                    socket = new DatagramSocket();
                    socket.setBroadcast(true);
                    socket.setSoTimeout(700);
                    byte[] payload = DISCOVERY_MAGIC.getBytes("UTF-8");
                    InetAddress broadcast = InetAddress.getByName("255.255.255.255");
                    DatagramPacket packet = new DatagramPacket(payload, payload.length, broadcast, DISCOVERY_PORT);
                    socket.send(packet);
                    socket.send(packet);

                    long deadline = System.currentTimeMillis() + 2500;
                    byte[] buffer = new byte[256];
                    while (System.currentTimeMillis() < deadline && found == null) {
                        try {
                            DatagramPacket reply = new DatagramPacket(buffer, buffer.length);
                            socket.receive(reply);
                            String text = new String(reply.getData(), 0, reply.getLength(), "UTF-8").trim();
                            if (text.startsWith("SOMNIA_STATION:")) {
                                found = text.substring("SOMNIA_STATION:".length()).trim();
                            }
                        } catch (SocketTimeoutException timeout) {
                            // 继续等，直到 deadline
                        }
                    }
                } catch (Exception error) {
                    found = null;
                } finally {
                    if (socket != null) {
                        socket.close();
                    }
                }

                final String result = found;
                if (done.compareAndSet(false, true)) {
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            if (result != null && normalize(result) != null) {
                                callback.onFound(normalize(result));
                            } else {
                                callback.onFailed();
                            }
                        }
                    });
                }
            }
        }).start();
    }

    // ---------------- 生命周期 ----------------
    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && web != null && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        String base = readBaseFromIntent(intent);
        if (base != null) {
            setIntent(intent);
            prefs.edit().putString(KEY_BASE, base).apply();
            openWeb(base);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (android.os.Build.VERSION.SDK_INT >= 24) {
            android.content.ComponentName component = new android.content.ComponentName(this, PaymentNotificationService.class);
            if (notificationAccessGranted()) {
                android.service.notification.NotificationListenerService.requestRebind(component);
                new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(new Runnable() {
                    @Override public void run() {
                        if (!notificationAccessGranted() || PaymentNotificationService.isConnected()) return;
                        android.content.ComponentName listener = new android.content.ComponentName(MainActivity.this, PaymentNotificationService.class);
                        android.content.pm.PackageManager pm = getPackageManager();
                        pm.setComponentEnabledSetting(listener, android.content.pm.PackageManager.COMPONENT_ENABLED_STATE_DISABLED, android.content.pm.PackageManager.DONT_KILL_APP);
                        pm.setComponentEnabledSetting(listener, android.content.pm.PackageManager.COMPONENT_ENABLED_STATE_ENABLED, android.content.pm.PackageManager.DONT_KILL_APP);
                    }
                }, 2000);
            }
        }
        if (web != null) {
            web.onResume();
            sendListenerStatus();
            if (listenerEnablePending) {
                listenerEnablePending = false;
                if (notificationAccessGranted()) {
                    new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(new Runnable() {
                        @Override public void run() {
                            if (web != null && isTrustedMerchantPage(web.getUrl())) prepareListener();
                        }
                    }, 2500);
                }
            }
        }
    }

    @Override
    protected void onPause() {
        if (web != null) {
            web.onPause();
        }
        super.onPause();
    }
}

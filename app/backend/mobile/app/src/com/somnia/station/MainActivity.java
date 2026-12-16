package com.somnia.station;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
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

import java.io.File;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.util.Locale;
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
    private static final String KEY_BAKED = "baked_server_base";
    private static final String DISCOVERY_MAGIC = "SOMNIA_STATION_DISCOVER";
    private static final int DISCOVERY_PORT = 8123;
    private static final int REQ_FILE = 1001;

    private WebView web;
    private SharedPreferences prefs;
    private String pendingFileLabel = "";
    private ValueCallback<Uri[]> fileCallback;
    private boolean listenerEnablePending;
    private volatile String bridgePageUrl = "";

    private UpdatePrefs updatePrefs;
    private UpdateChecker updateChecker;
    private UpdateDownloader updateDownloader;
    private ProgressDialog updateProgress;
    private AlertDialog updateDialog;
    private UpdateChecker.UpdateInfo availableUpdate;
    private File downloadedApk;
    private int pendingInstallVersion;
    private boolean installPermissionPending;
    private boolean updateCheckInFlight;
    private boolean updateDownloading;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        ServerTrust.init(this);
        String fromIntent = readBaseFromIntent(getIntent());
        // 构建脚本更换烘焙地址（如启用 HTTPS）时迁移已保存地址；本次启动的深链地址优先级更高
        String baked = getString(R.string.default_server_base);
        if (!baked.isEmpty() && !baked.equals(prefs.getString(KEY_BAKED, ""))) {
            prefs.edit().putString(KEY_BAKED, baked).apply();
            if (fromIntent == null) {
                prefs.edit().putString(KEY_BASE, baked).apply();
            }
        }
        if (fromIntent != null) {
            prefs.edit().putString(KEY_BASE, fromIntent).apply();
        }
        String saved = fromIntent != null ? fromIntent : prefs.getString(KEY_BASE, null);
        if (saved == null || saved.isEmpty()) {
            saved = baked;
            prefs.edit().putString(KEY_BASE, saved).apply();
        }
        openWeb(saved);
        updatePrefs = new UpdatePrefs(this);
        updateChecker = new UpdateChecker(this);
        updateDownloader = new UpdateDownloader(this);
        pendingInstallVersion = updatePrefs.pendingInstallVersionCode();
        new Thread(new Runnable() {
            @Override
            public void run() {
                UpdateDownloader.cleanup(MainActivity.this);
            }
        }, "somnia-update-cleanup").start();
        if (savedInstanceState == null) {
            // WebView 加载后再异步检查，不阻塞登录与工作台首屏
            new Handler(Looper.getMainLooper()).postDelayed(new Runnable() {
                @Override
                public void run() {
                    checkForUpdates(false);
                }
            }, 2500);
        }
    }

    private boolean notificationAccessGranted() {
        return PaymentNotificationService.hasNotificationAccess(this);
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
                public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {
                    // JS 桥在独立线程运行，不能调用 WebView.getUrl()（非 UI 线程会抛异常），改用此处缓存
                    bridgePageUrl = url;
                    super.doUpdateVisitedHistory(view, url, isReload);
                }

                @Override
                public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                    if (request != null && request.isForMainFrame()) {
                        showOfflineDialog();
                    }
                }

                @Override
                public void onReceivedSslError(WebView view, android.webkit.SslErrorHandler handler,
                                               android.net.http.SslError error) {
                    // 自签锁定部署：仅当失败请求指向烘焙的锁定服务器且叶证书指纹匹配时放行；
                    // 其余情况维持系统默认行为（拒绝加载）
                    if (ServerTrust.webViewErrorMatchesPinned(error)) {
                        handler.proceed();
                        return;
                    }
                    handler.cancel();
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

            // 下载兜底：JS 桥覆盖不到的普通 http(s) 文件链接交给系统 DownloadManager
            web.setDownloadListener(new android.webkit.DownloadListener() {
                @Override public void onDownloadStart(String url, String agent, String disposition,
                                                      String mime, long length) {
                    try {
                        Uri target = Uri.parse(url);
                        String name = target.getLastPathSegment();
                        if (name == null || name.isEmpty()) name = "somnia-download";
                        android.app.DownloadManager.Request request =
                                new android.app.DownloadManager.Request(target);
                        request.setNotificationVisibility(
                                android.app.DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                        String cookie = android.webkit.CookieManager.getInstance().getCookie(url);
                        if (cookie != null) request.addRequestHeader("Cookie", cookie);
                        request.setDestinationInExternalPublicDir(
                                android.os.Environment.DIRECTORY_DOWNLOADS, name);
                        android.app.DownloadManager manager =
                                (android.app.DownloadManager) getSystemService(DOWNLOAD_SERVICE);
                        if (manager == null) throw new IllegalStateException();
                        manager.enqueue(request);
                        Toast.makeText(MainActivity.this, "已开始下载", Toast.LENGTH_SHORT).show();
                    } catch (Exception error) {
                        Toast.makeText(MainActivity.this, "暂不支持该下载", Toast.LENGTH_SHORT).show();
                    }
                }
            });
            // 工作台 JS 桥：blob 下载在 WebView 里不生效，改为把文件内容交给原生保存
            web.addJavascriptInterface(new WorkbenchBridge(), "SomniaApp");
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
            PaymentNotificationService.requestConnection(this);
            Toast.makeText(this, "正在重新连接系统监听，请稍后查看监听状态", Toast.LENGTH_LONG).show();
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

    // ---------------- 应用更新（F-M015） ----------------
    private void checkForUpdates(final boolean manual) {
        if (updateChecker == null) {
            return;
        }
        if (updateCheckInFlight) {
            if (manual) {
                toastOnUiThread("正在检查更新，请稍候");
            }
            return;
        }
        updateCheckInFlight = true;
        updateChecker.check(manual, new UpdateChecker.Callback() {
            @Override
            public void onUpdate(UpdateChecker.UpdateInfo info) {
                updateCheckInFlight = false;
                if (isFinishing()) {
                    return;
                }
                availableUpdate = info;
                showUpdateDialog(info);
            }

            @Override
            public void onNoUpdate() {
                updateCheckInFlight = false;
                if (manual) {
                    toastOnUiThread("已是最新版本");
                }
            }

            @Override
            public void onSkipped() {
                updateCheckInFlight = false;
            }

            @Override
            public void onError() {
                updateCheckInFlight = false;
                if (manual) {
                    toastOnUiThread("检查更新失败，请稍后重试");
                }
            }
        });
    }

    private void showUpdateDialog(final UpdateChecker.UpdateInfo info) {
        if (isFinishing()) {
            return;
        }
        if (updateDialog != null && updateDialog.isShowing()) {
            updateDialog.dismiss();
        }
        final boolean force = info.isForceUpdate();
        String notes = info.notes == null ? "" : info.notes.trim();
        if (notes.isEmpty()) {
            notes = "包含稳定性与体验改进。";
        }
        notes = truncate(notes, 1000);
        String message = "新版本 " + info.versionName + "（" + formatSize(info.size) + "）\n\n" + notes;
        if (force) {
            message += "\n\n当前版本过低，需要更新后才能继续使用。";
        }
        AlertDialog.Builder builder = new AlertDialog.Builder(this)
                .setTitle(force ? "需要更新" : "发现新版本")
                .setMessage(message)
                .setPositiveButton("立即更新", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        updateDialog = null;
                        beginUpdate(info);
                    }
                });
        if (force) {
            builder.setNegativeButton("退出", new DialogInterface.OnClickListener() {
                @Override
                public void onClick(DialogInterface dialog, int which) {
                    updateDialog = null;
                    finish();
                }
            });
            builder.setCancelable(false);
        } else {
            builder.setNegativeButton("稍后", new DialogInterface.OnClickListener() {
                @Override
                public void onClick(DialogInterface dialog, int which) {
                    updateDialog = null;
                    snoozeUpdate(info);
                }
            });
            builder.setOnCancelListener(new DialogInterface.OnCancelListener() {
                @Override
                public void onCancel(DialogInterface dialog) {
                    updateDialog = null;
                    snoozeUpdate(info);
                }
            });
        }
        updateDialog = builder.show();
    }

    private void snoozeUpdate(UpdateChecker.UpdateInfo info) {
        if (updatePrefs != null) {
            updatePrefs.snooze(info.versionCode, System.currentTimeMillis() + UpdateChecker.AUTO_CHECK_INTERVAL_MS);
        }
    }

    private void beginUpdate(final UpdateChecker.UpdateInfo info) {
        downloadedApk = downloadedFile();
        if (downloadedApk != null && updatePrefs != null
                && updatePrefs.downloadedVersionCode() == info.versionCode) {
            UpdateInstaller.Verification verification = UpdateInstaller.verify(this, downloadedApk, info);
            if (verification.ok) {
                if (!UpdateInstaller.canInstall(this)) {
                    promptInstallPermission(info);
                    return;
                }
                startInstall(downloadedApk, info);
                return;
            }
            updatePrefs.clearDownloaded();
            downloadedApk = null;
        }
        startDownload(info);
    }

    private void startDownload(final UpdateChecker.UpdateInfo info) {
        if (updateDownloading || updateDownloader == null) {
            return;
        }
        updateDownloading = true;
        final ProgressDialog progress = new ProgressDialog(this);
        progress.setTitle("正在下载更新");
        progress.setMessage("正在下载 " + info.versionName + "…");
        progress.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        progress.setMax(100);
        progress.setCancelable(false);
        progress.setButton(DialogInterface.BUTTON_NEGATIVE, "取消", new DialogInterface.OnClickListener() {
            @Override
            public void onClick(DialogInterface dialog, int which) {
                if (updateDownloader != null) {
                    updateDownloader.cancel();
                }
            }
        });
        progress.show();
        updateProgress = progress;
        try {
            updateDownloader.start(info, new UpdateDownloader.Listener() {
                @Override
                public void onProgress(int percent) {
                    if (updateProgress != null) {
                        updateProgress.setProgress(percent);
                    }
                }

                @Override
                public void onComplete(File apk) {
                    updateDownloading = false;
                    dismissUpdateProgress();
                    if (isFinishing()) {
                        return;
                    }
                    downloadedApk = apk;
                    updatePrefs.setDownloaded(info.versionCode, apk.getAbsolutePath());
                    UpdateInstaller.Verification verification = UpdateInstaller.verify(MainActivity.this, apk, info);
                    if (!verification.ok) {
                        updatePrefs.clearDownloaded();
                        downloadedApk = null;
                        apk.delete();
                        showUpdateError(info, verification.message);
                        return;
                    }
                    if (!UpdateInstaller.canInstall(MainActivity.this)) {
                        promptInstallPermission(info);
                        return;
                    }
                    startInstall(apk, info);
                }

                @Override
                public void onError(String message) {
                    updateDownloading = false;
                    dismissUpdateProgress();
                    showUpdateError(info, message);
                }

                @Override
                public void onCancelled() {
                    updateDownloading = false;
                    dismissUpdateProgress();
                    toastOnUiThread("已取消下载");
                }
            });
        } catch (Exception error) {
            updateDownloading = false;
            dismissUpdateProgress();
            showUpdateError(info, "下载失败，请稍后重试");
        }
    }

    private void showUpdateError(final UpdateChecker.UpdateInfo info, String message) {
        if (isFinishing()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("更新失败")
                .setMessage(message)
                .setPositiveButton("重试", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        beginUpdate(info);
                    }
                })
                .setNeutralButton("打开 Gitee 页面", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        if (!UpdateInstaller.openReleasePage(MainActivity.this, info)) {
                            toastOnUiThread("无法打开浏览器");
                        }
                    }
                })
                .setNegativeButton("关闭", null)
                .show();
    }

    private void promptInstallPermission(final UpdateChecker.UpdateInfo info) {
        if (isFinishing()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("允许安装更新")
                .setMessage("Android 需要你允许「Somnia 点餐」安装未知应用。打开开关后返回，即可继续安装已下载的更新。")
                .setPositiveButton("前往设置", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        installPermissionPending = true;
                        try {
                            startActivity(UpdateInstaller.unknownSourcesIntent(MainActivity.this));
                        } catch (Exception error) {
                            installPermissionPending = false;
                            toastOnUiThread("请在系统设置中允许本应用安装未知应用");
                        }
                    }
                })
                .setNegativeButton("稍后", null)
                .show();
    }

    private void startInstall(File apk, final UpdateChecker.UpdateInfo info) {
        if (apk == null || !apk.isFile()) {
            showUpdateError(info, "安装包不存在，请重新下载");
            return;
        }
        UpdateInstaller.Verification verification = UpdateInstaller.verify(this, apk, info);
        if (!verification.ok) {
            updatePrefs.clearDownloaded();
            downloadedApk = null;
            apk.delete();
            showUpdateError(info, verification.message);
            return;
        }
        if (!UpdateInstaller.canInstall(this)) {
            promptInstallPermission(info);
            return;
        }
        if (UpdateInstaller.launchInstaller(this, apk)) {
            pendingInstallVersion = info.versionCode;
            updatePrefs.setPendingInstall(info.versionCode);
        } else {
            showInstallerFallback(info);
        }
    }

    private void showInstallerFallback(final UpdateChecker.UpdateInfo info) {
        if (isFinishing()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("无法打开系统安装器")
                .setMessage("可以改用系统下载管理器重新下载并在完成后自动安装，或用浏览器打开 Gitee 页面手动安装。")
                .setPositiveButton("下载管理器重试", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        if (UpdateInstaller.enqueueDownloadManager(MainActivity.this, info)) {
                            pendingInstallVersion = info.versionCode;
                            updatePrefs.setPendingInstall(info.versionCode);
                            toastOnUiThread("已开始下载，完成后会自动打开安装器");
                        } else {
                            toastOnUiThread("下载管理器不可用，请用浏览器打开 Gitee 页面");
                        }
                    }
                })
                .setNeutralButton("浏览器打开", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        if (!UpdateInstaller.openReleasePage(MainActivity.this, info)) {
                            toastOnUiThread("无法打开浏览器");
                        }
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void handleResumeUpdateState() {
        if (updatePrefs == null) {
            return;
        }
        if (pendingInstallVersion > 0) {
            int expected = pendingInstallVersion;
            pendingInstallVersion = 0;
            int current = UpdateChecker.currentVersionCode(this);
            if (current >= expected) {
                updatePrefs.clearPendingInstall();
                updatePrefs.clearDownloaded();
                updatePrefs.clearSnooze();
                UpdateDownloader.deleteCachedFiles(this);
                downloadedApk = null;
                toastOnUiThread("更新完成，当前版本 " + UpdateChecker.currentVersionName(this));
            } else {
                updatePrefs.clearPendingInstall();
                showInstallIncomplete();
            }
        }
        if (installPermissionPending) {
            installPermissionPending = false;
            if (UpdateInstaller.canInstall(this)) {
                File file = downloadedApk != null && downloadedApk.isFile() ? downloadedApk : downloadedFile();
                if (file != null) {
                    if (availableUpdate != null) {
                        startInstall(file, availableUpdate);
                    } else {
                        retryInstall();
                    }
                }
            }
        }
    }

    private void showInstallIncomplete() {
        if (isFinishing()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("安装未完成")
                .setMessage("系统安装器未完成安装。可以重试安装已下载的更新包，或稍后从设置页重新检查更新。")
                .setPositiveButton("重试", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        retryInstall();
                    }
                })
                .setNegativeButton("稍后", null)
                .show();
    }

    private void retryInstall() {
        File file = downloadedFile();
        if (file == null) {
            toastOnUiThread("安装包已清理，请重新检查更新");
            checkForUpdates(true);
            return;
        }
        if (!UpdateInstaller.canInstall(this)) {
            if (availableUpdate != null) {
                promptInstallPermission(availableUpdate);
            } else {
                toastOnUiThread("请在系统设置中允许本应用安装未知应用后重试");
            }
            return;
        }
        if (availableUpdate != null) {
            startInstall(file, availableUpdate);
            return;
        }
        int expected = updatePrefs.downloadedVersionCode();
        if (expected <= 0) {
            toastOnUiThread("安装包已清理，请重新检查更新");
            checkForUpdates(true);
            return;
        }
        pendingInstallVersion = expected;
        updatePrefs.setPendingInstall(expected);
        if (!UpdateInstaller.launchInstaller(this, file)) {
            pendingInstallVersion = 0;
            updatePrefs.clearPendingInstall();
            toastOnUiThread("无法打开系统安装器，请用浏览器打开 Gitee 页面手动安装");
        }
    }

    private File downloadedFile() {
        if (updatePrefs == null) {
            return null;
        }
        String path = updatePrefs.downloadedPath();
        if (path == null || path.isEmpty()) {
            return null;
        }
        File file = new File(path);
        return file.isFile() ? file : null;
    }

    private void dismissUpdateProgress() {
        if (updateProgress != null) {
            try {
                updateProgress.dismiss();
            } catch (Exception ignored) {
            }
            updateProgress = null;
        }
    }

    private static String truncate(String text, int maximum) {
        if (text == null) {
            return "";
        }
        return text.length() <= maximum ? text : text.substring(0, maximum) + "…";
    }

    private static String formatSize(long bytes) {
        if (bytes >= 1024 * 1024) {
            return String.format(Locale.US, "%.1f MB", bytes / (1024.0 * 1024.0));
        }
        return String.format(Locale.US, "%d KB", Math.max(1, bytes / 1024));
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
        PaymentNotificationService.requestConnection(this);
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
        handleResumeUpdateState();
    }

    @Override
    protected void onDestroy() {
        if (updateDownloader != null) {
            updateDownloader.cancel();
        }
        dismissUpdateProgress();
        if (updateDialog != null) {
            try {
                updateDialog.dismiss();
            } catch (Exception ignored) {
            }
            updateDialog = null;
        }
        super.onDestroy();
    }

    @Override
    protected void onPause() {
        if (web != null) {
            web.onPause();
        }
        super.onPause();
    }

    /**
     * 工作台页面专用桥。WebView 不处理 &lt;a download&gt; / blob 链接（静默无效），
     * 由 JS 把文件内容以 data URL 传进来，原生写入系统「下载」集合。
     * 只在可信商家工作台页面生效，且只接受 image/png data URL，不发起任何网络请求。
     */
    private class WorkbenchBridge {

        @android.webkit.JavascriptInterface
        public void saveBase64(String dataUrl, String filename) {
            // 整体兜底：桥方法抛回 JS 会被页面当作点击失败
            try {
                if (!isTrustedMerchantPage(bridgePageUrl)) return;
                if (dataUrl == null || !dataUrl.startsWith("data:image/png;base64,")) {
                    toastOnUiThread("暂不支持保存该类型文件");
                    return;
                }
                String name = sanitizeFilename(filename, "somnia-qr.png");
                String payload = dataUrl.substring(dataUrl.indexOf(',') + 1);
                byte[] bytes = android.util.Base64.decode(payload, android.util.Base64.DEFAULT);
                android.net.Uri target;
                android.content.ContentValues values = new android.content.ContentValues();
                values.put(android.provider.MediaStore.Downloads.DISPLAY_NAME, name);
                values.put(android.provider.MediaStore.Downloads.MIME_TYPE, "image/png");
                if (android.os.Build.VERSION.SDK_INT >= 29) {
                    values.put(android.provider.MediaStore.Downloads.IS_PENDING, 1);
                    target = getContentResolver().insert(
                            android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                } else {
                    java.io.File legacy = new java.io.File(
                            getExternalFilesDir(android.os.Environment.DIRECTORY_DOWNLOADS), name);
                    target = android.net.Uri.fromFile(legacy);
                }
                if (target == null) throw new IllegalStateException("insert failed");
                java.io.OutputStream out = getContentResolver().openOutputStream(target);
                if (out == null) throw new IllegalStateException("stream unavailable");
                try { out.write(bytes); out.flush(); } finally { out.close(); }
                if (android.os.Build.VERSION.SDK_INT >= 29) {
                    values.clear();
                    values.put(android.provider.MediaStore.Downloads.IS_PENDING, 0);
                    getContentResolver().update(target, values, null, null);
                }
                toastOnUiThread("已保存到「下载」：" + name);
            } catch (Exception error) {
                android.util.Log.e("SomniaBridge", "saveBase64 failed", error);
                toastOnUiThread("保存失败，请重试");
            }
        }

        /** 「在新窗口打开点餐页」改走系统浏览器，避免替换掉工作台页面。 */
        @android.webkit.JavascriptInterface
        public void openExternal(String url) {
            try {
                if (url == null || !(url.startsWith("http://") || url.startsWith("https://"))) return;
                final Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                runOnUiThread(new Runnable() { @Override public void run() {
                    try { startActivity(intent); }
                    catch (Exception error) { toastOnUiThread("无法打开浏览器"); }
                }});
            } catch (Exception error) {
                toastOnUiThread("无法打开浏览器");
            }
        }

        /** 设置页显示当前版本；仅可信商家页面可读。 */
        @android.webkit.JavascriptInterface
        public String appVersion() {
            if (!isTrustedMerchantPage(bridgePageUrl)) return "";
            return UpdateChecker.currentVersionName(MainActivity.this);
        }

        @android.webkit.JavascriptInterface
        public int appVersionCode() {
            if (!isTrustedMerchantPage(bridgePageUrl)) return 0;
            return UpdateChecker.currentVersionCode(MainActivity.this);
        }

        /** 设置页手动检查更新；弹窗、下载和安装全部由原生负责。 */
        @android.webkit.JavascriptInterface
        public void checkUpdate() {
            if (!isTrustedMerchantPage(bridgePageUrl)) return;
            runOnUiThread(new Runnable() {
                @Override public void run() {
                    checkForUpdates(true);
                }
            });
        }
    }

    private void toastOnUiThread(final String message) {
        runOnUiThread(new Runnable() { @Override public void run() {
            Toast.makeText(MainActivity.this, message, Toast.LENGTH_LONG).show();
        }});
    }

    private static String sanitizeFilename(String raw, String fallback) {
        String name = raw == null ? "" : raw.trim();
        if (name.isEmpty()) name = fallback;
        StringBuilder cleaned = new StringBuilder();
        for (int i = 0; i < name.length() && cleaned.length() < 80; i++) {
            char c = name.charAt(i);
            if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
                    || c == '.' || c == '_' || c == '-') {
                cleaned.append(c);
            } else {
                cleaned.append('_');
            }
        }
        return cleaned.length() == 0 ? fallback : cleaned.toString();
    }
}

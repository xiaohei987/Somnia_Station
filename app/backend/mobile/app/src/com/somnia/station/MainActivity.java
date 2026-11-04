package com.somnia.station;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Somnia Station 手机端（店员/店长工作台外壳）。
 *
 * 打开即连门店后端：默认尝试局域网自动发现（UDP 8123），失败则让用户填写地址。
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
            showSetup("首次使用：请填写门店电脑地址（同一 Wi-Fi）");
        } else {
            openWeb(saved);
        }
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

    // ---------------- 设置页（F-M009：暖色浅色视觉，与 /m/ 工作台一致） ----------------
    private void showSetup(String hint) {
        ScrollView scroller = new ScrollView(this);
        scroller.setFillViewport(true);
        scroller.setBackgroundColor(Color.parseColor("#F7F5F2"));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(16);
        root.setPadding(pad, dp(32), pad, dp(24));

        TextView title = new TextView(this);
        title.setText("Somnia Station");
        title.setTextSize(22);
        title.setTextColor(Color.parseColor("#1F2329"));
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("堂食扫码点餐 · 商家工作台");
        sub.setTextSize(13);
        sub.setTextColor(Color.parseColor("#475569"));
        sub.setPadding(0, dp(4), 0, dp(16));
        root.addView(sub);

        TextView tip = new TextView(this);
        tip.setText(hint + "\n更换地址或端口后需要重新登录；请尽量保持访问地址不变。");
        tip.setTextSize(13);
        tip.setTextColor(Color.parseColor("#93500A"));
        tip.setBackgroundColor(Color.parseColor("#FDF0E0"));
        tip.setPadding(dp(12), dp(12), dp(12), dp(12));
        LinearLayout.LayoutParams tipParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        android.graphics.drawable.GradientDrawable tipBg = new android.graphics.drawable.GradientDrawable();
        tipBg.setColor(Color.parseColor("#FDF0E0"));
        tipBg.setCornerRadius(dp(8));
        tip.setBackground(tipBg);
        root.addView(tip, tipParams);

        final EditText input = new EditText(this);
        input.setHint("http://192.168.1.10:8000");
        input.setText(prefs.getString(KEY_BASE, ""));
        input.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        input.setSingleLine(true);
        input.setTextSize(15);
        input.setTextColor(Color.parseColor("#1F2329"));
        input.setHintTextColor(Color.parseColor("#5B6472"));
        input.setPadding(dp(12), dp(12), dp(12), dp(12));
        input.setMinHeight(dp(48));
        android.graphics.drawable.GradientDrawable inputBg = new android.graphics.drawable.GradientDrawable();
        inputBg.setColor(Color.WHITE);
        inputBg.setCornerRadius(dp(8));
        inputBg.setStroke(dp(1), Color.parseColor("#838E9E"));
        input.setBackground(inputBg);
        LinearLayout.LayoutParams inputParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        inputParams.topMargin = dp(16);
        root.addView(input, inputParams);

        final TextView status = new TextView(this);
        status.setTextSize(13);
        status.setTextColor(Color.parseColor("#475569"));
        status.setPadding(0, dp(12), 0, dp(8));
        root.addView(status);

        Button discover = new Button(this);
        discover.setText("自动发现同一 Wi-Fi 下的门店电脑");
        discover.setTextSize(14);
        discover.setMinHeight(dp(48));
        discover.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                status.setText("正在搜索…（需手机与门店电脑连同一 Wi-Fi）");
                discoverServerAsync(new DiscoveryCallback() {
                    @Override
                    public void onFound(String base) {
                        input.setText(base);
                        status.setText("已找到：" + base);
                    }

                    @Override
                    public void onFailed() {
                        status.setText("没搜到。请确认电脑已启动、手机同一 Wi-Fi，然后手动填写地址（见电脑启动窗口打印的「手机同一 Wi-Fi」一行）。");
                    }
                });
            }
        });
        LinearLayout.LayoutParams discoverParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        discoverParams.topMargin = dp(8);
        root.addView(discover, discoverParams);

        Button save = new Button(this);
        save.setText("保存并连接");
        save.setTextColor(Color.WHITE);
        save.setTextSize(16);
        save.setTypeface(null, android.graphics.Typeface.BOLD);
        save.setMinHeight(dp(48));
        android.graphics.drawable.GradientDrawable saveBg = new android.graphics.drawable.GradientDrawable();
        saveBg.setColor(Color.parseColor("#B83D0B"));
        saveBg.setCornerRadius(dp(8));
        save.setBackground(saveBg);
        save.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String base = normalize(input.getText().toString());
                if (base == null) {
                    Toast.makeText(MainActivity.this, "地址格式应为 http://电脑IP:8000", Toast.LENGTH_LONG).show();
                    return;
                }
                prefs.edit().putString(KEY_BASE, base).apply();
                openWeb(base);
            }
        });
        LinearLayout.LayoutParams saveParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(48));
        saveParams.topMargin = dp(12);
        root.addView(save, saveParams);

        Button qr = new Button(this);
        qr.setText("扫桌上的二维码试试（浏览器打开）");
        qr.setTextSize(14);
        qr.setMinHeight(dp(48));
        qr.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                Toast.makeText(MainActivity.this, "顾客端直接用手机相机扫桌台码即可，无需本 App", Toast.LENGTH_LONG).show();
            }
        });
        LinearLayout.LayoutParams qrParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        qrParams.topMargin = dp(8);
        qrParams.bottomMargin = dp(8);
        root.addView(qr, qrParams);

        scroller.addView(root, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        setContentView(scroller);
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
                    return !url.startsWith("http");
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

    private void showOfflineDialog() {
        new AlertDialog.Builder(this)
                .setTitle("连不上门店")
                .setMessage("无法打开工作台页面。检查：\n1. 门店电脑上的 Somnia Station 是否在运行\n2. 手机与电脑是否连同一 Wi-Fi\n3. 地址是否填对（形如 http://192.168.1.10:8000）")
                .setPositiveButton("重新填地址", new android.content.DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(android.content.DialogInterface dialog, int which) {
                        showSetup("请确认门店电脑地址");
                    }
                })
                .setNegativeButton("重试", new android.content.DialogInterface.OnClickListener() {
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
                .show();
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
        if (web != null) {
            web.onResume();
        }
    }

    @Override
    protected void onPause() {
        if (web != null) {
            web.onPause();
        }
        super.onPause();
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }
}

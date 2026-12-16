package com.somnia.station;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Locale;

/**
 * 检查官方更新服务下发的商家 App 版本（F-M015）。
 *
 * 只访问构建期烘焙的 HTTPS 官方服务；只接受 Gitee Release 的 HTTPS APK 地址。
 * 检查失败与“没有更新”区分回调，自动检查失败不打扰商家。
 */
public final class UpdateChecker {
    static final String TAG = "SomniaUpdate";
    static final long AUTO_CHECK_INTERVAL_MS = 24L * 60 * 60 * 1000;
    private static final int MAX_RESPONSE_BYTES = 64 * 1024;
    static final long MAX_APK_BYTES = 20L * 1024 * 1024;
    private static final long CONNECT_TIMEOUT_MS = 5000;
    private static final long READ_TIMEOUT_MS = 8000;

    public static final class UpdateInfo {
        public final int versionCode;
        public final String versionName;
        public final int minVersionCode;
        public final String channel;
        public final String apkUrl;
        public final String sha256;
        public final long size;
        public final String notes;
        public final String publishedAt;
        public final int currentVersionCode;

        UpdateInfo(int versionCode, String versionName, int minVersionCode, String channel,
                   String apkUrl, String sha256, long size, String notes, String publishedAt,
                   int currentVersionCode) {
            this.versionCode = versionCode;
            this.versionName = versionName;
            this.minVersionCode = minVersionCode;
            this.channel = channel;
            this.apkUrl = apkUrl;
            this.sha256 = sha256;
            this.size = size;
            this.notes = notes;
            this.publishedAt = publishedAt;
            this.currentVersionCode = currentVersionCode;
        }

        public boolean isUpdateAvailable() {
            return versionCode > currentVersionCode;
        }

        public boolean isForceUpdate() {
            return currentVersionCode < minVersionCode;
        }

        /** Gitee Release 页面（下载器兜底失败时用浏览器打开）。 */
        public String releasePageUrl() {
            try {
                URL url = new URL(apkUrl);
                String path = url.getPath();
                String marker = "/releases/download/";
                int start = path.indexOf(marker);
                if (start > 0) {
                    String rest = path.substring(start + marker.length());
                    int slash = rest.indexOf('/');
                    if (slash > 0) {
                        return "https://" + url.getHost() + path.substring(0, start)
                                + "/releases/tag/" + rest.substring(0, slash);
                    }
                }
            } catch (Exception ignored) {
            }
            return apkUrl;
        }
    }

    public interface Callback {
        void onUpdate(UpdateInfo info);

        void onNoUpdate();

        void onSkipped();

        void onError();
    }

    private final Context context;
    private final Handler main = new Handler(Looper.getMainLooper());

    public UpdateChecker(Context context) {
        this.context = context.getApplicationContext();
    }

    public void check(final boolean manual, final Callback callback) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                UpdatePrefs prefs = new UpdatePrefs(context);
                long now = System.currentTimeMillis();
                if (!manual && !prefs.autoCheckDue(now, AUTO_CHECK_INTERVAL_MS)) {
                    postSkipped(callback);
                    return;
                }
                UpdateInfo info;
                try {
                    info = fetch();
                } catch (Exception error) {
                    Log.w(TAG, "update check failed: " + error.getClass().getSimpleName());
                    postError(callback);
                    return;
                }
                prefs.markChecked(now);
                if (info == null || !info.isUpdateAvailable()) {
                    Log.i(TAG, "update check: no update");
                    postNoUpdate(callback);
                    return;
                }
                Log.i(TAG, "update available versionCode=" + info.versionCode + " channel=" + info.channel);
                if (!manual && !info.isForceUpdate() && prefs.isSnoozed(info.versionCode, now)) {
                    postSkipped(callback);
                    return;
                }
                postUpdate(callback, info);
            }
        }, "somnia-update-check").start();
    }

    private void postUpdate(final Callback callback, final UpdateInfo info) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onUpdate(info);
            }
        });
    }

    private void postNoUpdate(final Callback callback) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onNoUpdate();
            }
        });
    }

    private void postSkipped(final Callback callback) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onSkipped();
            }
        });
    }

    private void postError(final Callback callback) {
        main.post(new Runnable() {
            @Override
            public void run() {
                callback.onError();
            }
        });
    }

    private UpdateInfo fetch() throws Exception {
        String base = serviceBase();
        String channel = channel();
        URL url = new URL(base + "/api/v1/app/update?channel=" + channel);
        HttpURLConnection connection = (HttpURLConnection) url.openConnection();
        connection.setRequestMethod("GET");
        connection.setConnectTimeout((int) CONNECT_TIMEOUT_MS);
        connection.setReadTimeout((int) READ_TIMEOUT_MS);
        connection.setInstanceFollowRedirects(false);
        connection.setRequestProperty("User-Agent", "SomniaStationUpdater/1.0");
        connection.setRequestProperty("Accept", "application/json");
        try {
            int status = connection.getResponseCode();
            InputStream stream = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
            String text = readLimited(stream);
            JSONObject root = new JSONObject(text);
            int code = root.optInt("code", -1);
            if (status == 404 && code == 4040) {
                return null;
            }
            if (status != 200 || code != 0) {
                throw new IllegalStateException("update service status " + status + "/" + code);
            }
            JSONObject data = root.optJSONObject("data");
            if (data == null) {
                throw new IllegalArgumentException("missing data");
            }
            return parse(data, channel);
        } finally {
            connection.disconnect();
        }
    }

    private UpdateInfo parse(JSONObject data, String expectedChannel) throws Exception {
        int versionCode = requireInt(data, "versionCode", 1, 2000000000);
        String versionName = requireText(data, "versionName", 64, true);
        if (!versionName.matches("^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")) {
            throw new IllegalArgumentException("versionName");
        }
        int minVersionCode = requireInt(data, "minVersionCode", 0, versionCode);
        String channel = requireText(data, "channel", 8, true);
        if (!expectedChannel.equals(channel)) {
            throw new IllegalArgumentException("channel");
        }
        String apkUrl = requireText(data, "apkUrl", 2048, true);
        validateApkUrl(apkUrl);
        String sha256 = requireText(data, "sha256", 64, true);
        if (!sha256.matches("^[0-9a-f]{64}$")) {
            throw new IllegalArgumentException("sha256");
        }
        long size = requireSize(data);
        String notes = requireText(data, "notes", 2000, false);
        String publishedAt = requireText(data, "publishedAt", 64, false);
        return new UpdateInfo(versionCode, versionName, minVersionCode, channel, apkUrl,
                sha256, size, notes, publishedAt, currentVersionCode(context));
    }

    private String serviceBase() {
        String base = context.getString(R.string.update_service_base).trim();
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        try {
            URL url = new URL(base);
            if (!"https".equalsIgnoreCase(url.getProtocol()) || url.getHost() == null
                    || url.getHost().isEmpty() || url.getUserInfo() != null
                    || url.getQuery() != null || url.getRef() != null
                    || !(url.getPath().isEmpty() || "/".equals(url.getPath()))
                    || (url.getPort() != -1 && url.getPort() != 443)) {
                throw new IllegalArgumentException("update_service_base");
            }
        } catch (Exception error) {
            throw new IllegalStateException("update service base is not a trusted HTTPS origin");
        }
        return base;
    }

    private String channel() {
        String channel = context.getString(R.string.update_channel).trim().toLowerCase(Locale.US);
        if (!"stable".equals(channel) && !"beta".equals(channel)) {
            throw new IllegalStateException("update_channel");
        }
        return channel;
    }

    private static void validateApkUrl(String value) throws Exception {
        URL url = new URL(value);
        String path = url.getPath() == null ? "" : url.getPath();
        if (!"https".equalsIgnoreCase(url.getProtocol())
                || url.getHost() == null || !"gitee.com".equalsIgnoreCase(url.getHost())
                || url.getUserInfo() != null
                || (url.getPort() != -1 && url.getPort() != 443)
                || url.getQuery() != null || url.getRef() != null
                || !path.startsWith("/") || !path.contains("/releases/download/")
                || !path.toLowerCase(Locale.US).endsWith(".apk")) {
            throw new IllegalArgumentException("apkUrl");
        }
    }

    private static int requireInt(JSONObject object, String key, int minimum, int maximum) throws Exception {
        Object raw = object.get(key);
        if (!(raw instanceof Integer)) {
            throw new IllegalArgumentException(key);
        }
        int value = (Integer) raw;
        if (value < minimum || value > maximum) {
            throw new IllegalArgumentException(key);
        }
        return value;
    }

    private static long requireSize(JSONObject object) throws Exception {
        Object raw = object.get("size");
        long value;
        if (raw instanceof Integer) {
            value = (Integer) raw;
        } else if (raw instanceof Long) {
            value = (Long) raw;
        } else {
            throw new IllegalArgumentException("size");
        }
        if (value <= 0 || value > MAX_APK_BYTES) {
            throw new IllegalArgumentException("size");
        }
        return value;
    }

    private static String requireText(JSONObject object, String key, int maximum, boolean required) throws Exception {
        if (!object.has(key) || object.isNull(key)) {
            if (required) {
                throw new IllegalArgumentException(key);
            }
            return "";
        }
        Object raw = object.get(key);
        if (!(raw instanceof String)) {
            throw new IllegalArgumentException(key);
        }
        String value = (String) raw;
        if ((required && value.isEmpty()) || value.length() > maximum) {
            throw new IllegalArgumentException(key);
        }
        return value;
    }

    private static String readLimited(InputStream stream) throws Exception {
        if (stream == null) {
            throw new IllegalStateException("empty response");
        }
        try {
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            byte[] buffer = new byte[4096];
            int read;
            int total = 0;
            while ((read = stream.read(buffer)) != -1) {
                total += read;
                if (total > MAX_RESPONSE_BYTES) {
                    throw new IllegalStateException("response too large");
                }
                output.write(buffer, 0, read);
            }
            return new String(output.toByteArray(), "UTF-8");
        } finally {
            stream.close();
        }
    }

    static int currentVersionCode(Context context) {
        try {
            PackageInfo info = context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
            if (Build.VERSION.SDK_INT >= 28) {
                return (int) info.getLongVersionCode();
            }
            return info.versionCode;
        } catch (Exception error) {
            return 0;
        }
    }

    static String currentVersionName(Context context) {
        try {
            PackageInfo info = context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
            return info.versionName == null ? "" : info.versionName;
        } catch (Exception error) {
            return "";
        }
    }
}

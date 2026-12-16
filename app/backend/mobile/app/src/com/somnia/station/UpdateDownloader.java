package com.somnia.station;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.StatFs;
import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Locale;

/**
 * 从 Gitee Release 下载 APK 到应用私有缓存，边下边校验大小与 SHA-256。
 * 只接受官方接口下发的 HTTPS Gitee 地址；每一跳重定向都重新校验主机。
 */
public final class UpdateDownloader {
    private static final String TAG = "SomniaUpdate";
    private static final int MAX_REDIRECTS = 5;
    private static final int CONNECT_TIMEOUT_MS = 5000;
    private static final int READ_TIMEOUT_MS = 10000;
    private static final long MIN_FREE_SPACE_MARGIN = 1024 * 1024;

    public interface Listener {
        void onProgress(int percent);

        void onComplete(File apk);

        void onError(String message);

        void onCancelled();
    }

    private static final class VerificationException extends Exception {
        VerificationException(String message) {
            super(message);
        }
    }

    private static final class CancelledException extends Exception {
    }

    private final Context context;
    private final Handler main = new Handler(Looper.getMainLooper());
    private volatile boolean cancelled;
    private volatile HttpURLConnection connection;
    private volatile Thread thread;

    public UpdateDownloader(Context context) {
        this.context = context.getApplicationContext();
    }

    public void start(final UpdateChecker.UpdateInfo info, final Listener listener) {
        if (thread != null && thread.isAlive()) {
            throw new IllegalStateException("download already running");
        }
        cancelled = false;
        Log.i(TAG, "download start versionCode=" + info.versionCode);
        thread = new Thread(new Runnable() {
            @Override
            public void run() {
                download(info, listener);
            }
        }, "somnia-update-download");
        thread.start();
    }

    public void cancel() {
        cancelled = true;
        HttpURLConnection active = connection;
        if (active != null) {
            try {
                active.disconnect();
            } catch (Exception ignored) {
            }
        }
    }

    public boolean isRunning() {
        Thread active = thread;
        return active != null && active.isAlive() && !cancelled;
    }

    private void download(UpdateChecker.UpdateInfo info, Listener listener) {
        File updates = updatesDir(context);
        if (!updates.isDirectory() && !updates.mkdirs()) {
            postError(listener, "无法创建更新缓存目录");
            return;
        }
        deletePartFiles(updates);
        File part = null;
        try {
            File target = new File(updates, fileName(info.apkUrl));
            part = new File(updates, target.getName() + ".part");
            ensureFreeSpace(updates, info.size);
            URL current = new URL(info.apkUrl);
            for (int hop = 0; hop <= MAX_REDIRECTS; hop++) {
                validateAssetUrl(current);
                HttpURLConnection conn = (HttpURLConnection) current.openConnection();
                connection = conn;
                conn.setRequestMethod("GET");
                conn.setConnectTimeout(CONNECT_TIMEOUT_MS);
                conn.setReadTimeout(READ_TIMEOUT_MS);
                conn.setInstanceFollowRedirects(false);
                conn.setRequestProperty("User-Agent", "SomniaStationUpdater/1.0");
                conn.setRequestProperty("Accept", "application/vnd.android.package-archive,*/*");
                int status = conn.getResponseCode();
                if (status == 301 || status == 302 || status == 303 || status == 307 || status == 308) {
                    String location = conn.getHeaderField("Location");
                    conn.disconnect();
                    connection = null;
                    if (location == null || location.trim().isEmpty()) {
                        throw new IOException("重定向缺少地址");
                    }
                    current = new URL(current, location);
                    continue;
                }
                if (status != 200) {
                    throw new IOException("下载服务返回 " + status);
                }
                long declared = parseLong(conn.getHeaderField("Content-Length"));
                if (declared > 0 && declared != info.size) {
                    throw new VerificationException("安装包大小不一致");
                }
                save(conn, part, info, listener);
                connection = null;
                File finalFile = new File(updates, target.getName());
                if (finalFile.exists() && !finalFile.delete()) {
                    throw new IOException("无法替换旧安装包");
                }
                if (!part.renameTo(finalFile)) {
                    throw new IOException("无法保存安装包");
                }
                Log.i(TAG, "download verified versionCode=" + info.versionCode);
                postComplete(listener, finalFile);
                return;
            }
            throw new IOException("重定向次数过多");
        } catch (CancelledException error) {
            deleteQuietly(part);
            postCancelled(listener);
        } catch (VerificationException error) {
            deleteQuietly(part);
            Log.w(TAG, "update download verification failed: " + error.getMessage());
            postError(listener, "安装包校验失败，请重试");
        } catch (Exception error) {
            deleteQuietly(part);
            if (cancelled) {
                postCancelled(listener);
            } else {
                Log.w(TAG, "update download failed: " + error.getClass().getSimpleName());
                postError(listener, "下载失败，请检查网络后重试");
            }
        } finally {
            HttpURLConnection active = connection;
            if (active != null) {
                active.disconnect();
            }
            connection = null;
        }
    }

    private void save(HttpURLConnection conn, File part, UpdateChecker.UpdateInfo info,
                      Listener listener) throws Exception {
        InputStream input = conn.getInputStream();
        FileOutputStream output = new FileOutputStream(part);
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        long total = 0;
        int lastPercent = -1;
        try {
            byte[] buffer = new byte[16 * 1024];
            int read;
            while ((read = input.read(buffer)) != -1) {
                if (cancelled) {
                    throw new CancelledException();
                }
                total += read;
                if (total > info.size) {
                    throw new VerificationException("安装包超过声明大小");
                }
                output.write(buffer, 0, read);
                digest.update(buffer, 0, read);
                int percent = (int) (total * 100 / info.size);
                if (percent != lastPercent) {
                    lastPercent = percent;
                    postProgress(listener, percent);
                }
            }
            output.getFD().sync();
        } finally {
            try {
                output.close();
            } catch (Exception ignored) {
            }
            try {
                input.close();
            } catch (Exception ignored) {
            }
        }
        if (total != info.size) {
            throw new VerificationException("安装包大小不一致");
        }
        String actual = hex(digest.digest());
        if (!actual.equals(info.sha256)) {
            throw new VerificationException("SHA-256 不一致");
        }
    }

    private static void validateAssetUrl(URL url) throws IOException {
        String path = url.getPath() == null ? "" : url.getPath();
        String host = url.getHost() == null ? "" : url.getHost().toLowerCase(Locale.US);
        if (!"https".equalsIgnoreCase(url.getProtocol())
                || !("gitee.com".equals(host) || "foruda.gitee.com".equals(host))
                || url.getUserInfo() != null
                || (url.getPort() != -1 && url.getPort() != 443)
                || url.getRef() != null
                || !path.startsWith("/")) {
            throw new IOException("下载地址不在允许的 Gitee 主机");
        }
    }

    private static void ensureFreeSpace(File directory, long size) throws IOException {
        StatFs stat = new StatFs(directory.getAbsolutePath());
        long available = stat.getAvailableBytes();
        if (available < size + MIN_FREE_SPACE_MARGIN) {
            throw new IOException("磁盘空间不足");
        }
    }

    private static String fileName(String apkUrl) throws IOException {
        String path = new URL(apkUrl).getPath();
        String name = path.substring(path.lastIndexOf('/') + 1);
        if (name.isEmpty() || !name.toLowerCase(Locale.US).endsWith(".apk")) {
            throw new IOException("安装包文件名不合法");
        }
        StringBuilder cleaned = new StringBuilder();
        for (int i = 0; i < name.length() && cleaned.length() < 100; i++) {
            char c = name.charAt(i);
            if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
                    || c == '.' || c == '_' || c == '-') {
                cleaned.append(c);
            } else {
                cleaned.append('_');
            }
        }
        return cleaned.length() == 0 ? "SomniaStation-update.apk" : cleaned.toString();
    }

    private static long parseLong(String value) {
        if (value == null) {
            return -1;
        }
        try {
            return Long.parseLong(value.trim());
        } catch (NumberFormatException error) {
            return -1;
        }
    }

    private static String hex(byte[] bytes) {
        StringBuilder result = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) {
            result.append(String.format(Locale.US, "%02x", value & 0xff));
        }
        return result.toString();
    }

    static File updatesDir(Context context) {
        return new File(context.getCacheDir(), "updates");
    }

    /** 启动时清理超过 24 小时的旧 APK 与临时文件。 */
    static void cleanup(Context context) {
        File directory = updatesDir(context);
        File[] files = directory.listFiles();
        if (files == null) {
            return;
        }
        long threshold = System.currentTimeMillis() - 24L * 60 * 60 * 1000;
        for (File file : files) {
            if (file.isFile() && file.lastModified() < threshold) {
                deleteQuietly(file);
            }
        }
    }

    static void deleteCachedFiles(Context context) {
        File[] files = updatesDir(context).listFiles();
        if (files == null) {
            return;
        }
        for (File file : files) {
            if (file.isFile()) {
                deleteQuietly(file);
            }
        }
    }

    private static void deletePartFiles(File directory) {
        File[] files = directory.listFiles();
        if (files == null) {
            return;
        }
        for (File file : files) {
            if (file.isFile() && file.getName().endsWith(".part")) {
                deleteQuietly(file);
            }
        }
    }

    private static void deleteQuietly(File file) {
        try {
            if (file != null && file.exists()) {
                file.delete();
            }
        } catch (Exception ignored) {
        }
    }

    private void postProgress(final Listener listener, final int percent) {
        main.post(new Runnable() {
            @Override
            public void run() {
                listener.onProgress(percent);
            }
        });
    }

    private void postComplete(final Listener listener, final File apk) {
        main.post(new Runnable() {
            @Override
            public void run() {
                listener.onComplete(apk);
            }
        });
    }

    private void postError(final Listener listener, final String message) {
        main.post(new Runnable() {
            @Override
            public void run() {
                listener.onError(message);
            }
        });
    }

    private void postCancelled(final Listener listener) {
        main.post(new Runnable() {
            @Override
            public void run() {
                listener.onCancelled();
            }
        });
    }
}

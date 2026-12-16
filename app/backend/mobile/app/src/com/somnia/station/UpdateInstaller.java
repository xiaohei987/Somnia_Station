package com.somnia.station;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.Settings;
import android.util.Log;

import java.io.File;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;

/** 校验下载 APK 的版本与签名，并通过系统安装器覆盖安装。 */
final class UpdateInstaller {
    static final String MIME = "application/vnd.android.package-archive";
    private static final String TAG = "SomniaUpdate";

    static final class Verification {
        final boolean ok;
        final String message;

        Verification(boolean ok, String message) {
            this.ok = ok;
            this.message = message;
        }
    }

    private UpdateInstaller() {
    }

    static Verification verify(Context context, File apk, UpdateChecker.UpdateInfo info) {
        PackageManager manager = context.getPackageManager();
        int flags = Build.VERSION.SDK_INT >= 28
                ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
        PackageInfo archive;
        try {
            archive = manager.getPackageArchiveInfo(apk.getAbsolutePath(), flags);
        } catch (Exception error) {
            return new Verification(false, "无法读取安装包");
        }
        if (archive == null) {
            return new Verification(false, "安装包已损坏，请重新下载");
        }
        if (!context.getPackageName().equals(archive.packageName)) {
            return new Verification(false, "安装包与本应用不匹配");
        }
        int archiveVersion = Build.VERSION.SDK_INT >= 28 ? (int) archive.getLongVersionCode() : archive.versionCode;
        if (archiveVersion != info.versionCode) {
            return new Verification(false, "安装包版本号不一致，请重新下载");
        }
        PackageInfo installed;
        try {
            installed = manager.getPackageInfo(context.getPackageName(), flags);
        } catch (Exception error) {
            return new Verification(false, "无法读取当前应用签名");
        }
        if (!sameSignatures(signatures(archive), signatures(installed))) {
            return new Verification(false, "安装包签名不一致，请联系管理员");
        }
        return new Verification(true, "");
    }

    private static Signature[] signatures(PackageInfo info) {
        if (Build.VERSION.SDK_INT >= 28 && info.signingInfo != null) {
            return info.signingInfo.getApkContentsSigners();
        }
        return info.signatures;
    }

    private static boolean sameSignatures(Signature[] first, Signature[] second) {
        Set<String> left = digests(first);
        Set<String> right = digests(second);
        return !left.isEmpty() && left.equals(right);
    }

    private static Set<String> digests(Signature[] signatures) {
        Set<String> result = new HashSet<String>();
        if (signatures == null) {
            return result;
        }
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            for (Signature signature : signatures) {
                StringBuilder hex = new StringBuilder();
                for (byte value : digest.digest(signature.toByteArray())) {
                    hex.append(String.format(Locale.US, "%02x", value & 0xff));
                }
                result.add(hex.toString());
            }
        } catch (Exception ignored) {
        }
        return result;
    }

    static boolean canInstall(Context context) {
        if (Build.VERSION.SDK_INT >= 26) {
            try {
                return context.getPackageManager().canRequestPackageInstalls();
            } catch (Exception error) {
                return false;
            }
        }
        return true;
    }

    static Intent unknownSourcesIntent(Context context) {
        if (Build.VERSION.SDK_INT >= 26) {
            Intent intent = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES);
            intent.setData(Uri.parse("package:" + context.getPackageName()));
            return intent;
        }
        return new Intent(Settings.ACTION_SECURITY_SETTINGS);
    }

    static boolean launchInstaller(Activity activity, File apk) {
        try {
            Uri uri = UpdateFileProvider.uriFor(activity, apk);
            Intent intent = new Intent(Intent.ACTION_VIEW);
            intent.setDataAndType(uri, MIME);
            intent.setClipData(ClipData.newRawUri("", uri));
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return true;
        } catch (Exception error) {
            Log.w(TAG, "content installer unavailable: " + error.getClass().getSimpleName());
            return false;
        }
    }

    static boolean openReleasePage(Context context, UpdateChecker.UpdateInfo info) {
        try {
            Uri uri = Uri.parse(info.releasePageUrl());
            if (!"https".equalsIgnoreCase(uri.getScheme())
                    || uri.getHost() == null
                    || !"gitee.com".equalsIgnoreCase(uri.getHost())) {
                return false;
            }
            Intent intent = new Intent(Intent.ACTION_VIEW, uri);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(intent);
            return true;
        } catch (Exception error) {
            return false;
        }
    }

    /** 厂商安装器不识别 content:// 时的兜底：交给系统 DownloadManager，完成后由接收器拉起安装。 */
    static boolean enqueueDownloadManager(Context context, UpdateChecker.UpdateInfo info) {
        try {
            DownloadManager manager = (DownloadManager) context.getSystemService(Context.DOWNLOAD_SERVICE);
            if (manager == null) {
                return false;
            }
            String name = "SomniaStation-" + info.versionName + ".apk";
            File folder = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            if (folder != null) {
                File existing = new File(folder, name);
                if (existing.exists()) {
                    existing.delete();
                }
            }
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(info.apkUrl));
            request.setMimeType(MIME);
            request.setTitle("Somnia 点餐 " + info.versionName);
            request.setDescription("正在下载更新安装包");
            request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            request.setDestinationInExternalFilesDir(context, Environment.DIRECTORY_DOWNLOADS, name);
            long id = manager.enqueue(request);
            if (id <= 0) {
                return false;
            }
            new UpdatePrefs(context).setDownloadManagerId(id);
            return true;
        } catch (Exception error) {
            Log.w(TAG, "download manager fallback failed: " + error.getClass().getSimpleName());
            return false;
        }
    }

    static void launchInstalledUri(Context context, Uri uri) {
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(uri, MIME);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            context.startActivity(intent);
        } catch (Exception error) {
            Log.w(TAG, "download manager installer failed: " + error.getClass().getSimpleName());
        }
    }
}

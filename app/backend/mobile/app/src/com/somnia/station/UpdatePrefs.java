package com.somnia.station;

import android.content.Context;
import android.content.SharedPreferences;

/** App 更新状态：检查节流、“稍后”、已下载安装包与下载管理器兜底 ID。 */
final class UpdatePrefs {
    private static final String FILE = "somnia_update";
    private static final String KEY_LAST_CHECK = "last_check_at";
    private static final String KEY_SNOOZE_VERSION = "snoozed_version_code";
    private static final String KEY_SNOOZE_UNTIL = "snooze_until";
    private static final String KEY_DOWNLOADED_VERSION = "downloaded_version_code";
    private static final String KEY_DOWNLOADED_PATH = "downloaded_path";
    private static final String KEY_PENDING_INSTALL = "pending_install_version_code";
    private static final String KEY_DOWNLOAD_ID = "download_manager_id";

    private final SharedPreferences prefs;

    UpdatePrefs(Context context) {
        prefs = context.getSharedPreferences(FILE, Context.MODE_PRIVATE);
    }

    long lastCheckAt() {
        return prefs.getLong(KEY_LAST_CHECK, 0L);
    }

    void markChecked(long now) {
        prefs.edit().putLong(KEY_LAST_CHECK, now).apply();
    }

    boolean autoCheckDue(long now, long intervalMillis) {
        long last = lastCheckAt();
        return last <= 0 || now < last || now - last >= intervalMillis;
    }

    int snoozedVersionCode() {
        return prefs.getInt(KEY_SNOOZE_VERSION, 0);
    }

    boolean isSnoozed(int versionCode, long now) {
        return snoozedVersionCode() == versionCode && now < prefs.getLong(KEY_SNOOZE_UNTIL, 0L);
    }

    void snooze(int versionCode, long until) {
        prefs.edit().putInt(KEY_SNOOZE_VERSION, versionCode).putLong(KEY_SNOOZE_UNTIL, until).apply();
    }

    void clearSnooze() {
        prefs.edit().remove(KEY_SNOOZE_VERSION).remove(KEY_SNOOZE_UNTIL).apply();
    }

    void setDownloaded(int versionCode, String path) {
        prefs.edit().putInt(KEY_DOWNLOADED_VERSION, versionCode)
                .putString(KEY_DOWNLOADED_PATH, path).commit();
    }

    int downloadedVersionCode() {
        return prefs.getInt(KEY_DOWNLOADED_VERSION, 0);
    }

    String downloadedPath() {
        return prefs.getString(KEY_DOWNLOADED_PATH, "");
    }

    void clearDownloaded() {
        prefs.edit().remove(KEY_DOWNLOADED_VERSION).remove(KEY_DOWNLOADED_PATH).commit();
    }

    void setPendingInstall(int versionCode) {
        prefs.edit().putInt(KEY_PENDING_INSTALL, versionCode).commit();
    }

    int pendingInstallVersionCode() {
        return prefs.getInt(KEY_PENDING_INSTALL, 0);
    }

    void clearPendingInstall() {
        prefs.edit().remove(KEY_PENDING_INSTALL).commit();
    }

    void setDownloadManagerId(long id) {
        prefs.edit().putLong(KEY_DOWNLOAD_ID, id).commit();
    }

    long downloadManagerId() {
        return prefs.getLong(KEY_DOWNLOAD_ID, 0L);
    }

    void clearDownloadManagerId() {
        prefs.edit().remove(KEY_DOWNLOAD_ID).commit();
    }
}

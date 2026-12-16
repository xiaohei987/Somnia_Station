package com.somnia.station;

import android.app.DownloadManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.util.Log;

/** DownloadManager 兜底下载完成后拉起系统安装器。 */
public final class UpdateInstallReceiver extends BroadcastReceiver {
    private static final String TAG = "SomniaUpdate";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || !DownloadManager.ACTION_DOWNLOAD_COMPLETE.equals(intent.getAction())) {
            return;
        }
        long id = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1);
        UpdatePrefs prefs = new UpdatePrefs(context);
        if (id <= 0 || id != prefs.downloadManagerId()) {
            return;
        }
        DownloadManager manager = (DownloadManager) context.getSystemService(Context.DOWNLOAD_SERVICE);
        if (manager == null) {
            prefs.clearDownloadManagerId();
            return;
        }
        boolean successful = false;
        Cursor cursor = null;
        try {
            cursor = manager.query(new DownloadManager.Query().setFilterById(id));
            if (cursor != null && cursor.moveToFirst()) {
                int index = cursor.getColumnIndex(DownloadManager.COLUMN_STATUS);
                successful = index >= 0 && cursor.getInt(index) == DownloadManager.STATUS_SUCCESSFUL;
            }
        } catch (Exception error) {
            Log.w(TAG, "download manager query failed");
        } finally {
            if (cursor != null) {
                cursor.close();
            }
        }
        prefs.clearDownloadManagerId();
        if (!successful) {
            return;
        }
        Uri uri = manager.getUriForDownloadedFile(id);
        if (uri == null) {
            Log.w(TAG, "download manager uri unavailable");
            return;
        }
        UpdateInstaller.launchInstalledUri(context, uri);
    }
}

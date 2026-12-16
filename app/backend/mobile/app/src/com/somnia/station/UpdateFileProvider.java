package com.somnia.station;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.util.Locale;

/** 最小 ContentProvider：只把缓存目录里的 APK 以只读 content:// 暴露给系统安装器。 */
public final class UpdateFileProvider extends ContentProvider {
    static final String AUTHORITY = "com.somnia.station.updates";

    static Uri uriFor(Context context, File file) {
        return new Uri.Builder().scheme("content").authority(AUTHORITY)
                .appendPath(file.getName()).build();
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public String getType(Uri uri) {
        return "application/vnd.android.package-archive";
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) {
            throw new FileNotFoundException("更新安装包只允许只读访问");
        }
        Context context = getContext();
        if (context == null) {
            throw new FileNotFoundException("provider unavailable");
        }
        String name = uri.getLastPathSegment();
        if (name == null || name.isEmpty() || name.contains("..") || name.contains("/") || name.contains("\\")
                || !name.toLowerCase(Locale.US).endsWith(".apk")) {
            throw new FileNotFoundException("invalid apk name");
        }
        File root = new File(context.getCacheDir(), "updates").getAbsoluteFile();
        File target = new File(root, name).getAbsoluteFile();
        try {
            if (!target.getCanonicalPath().startsWith(root.getCanonicalPath() + File.separator)) {
                throw new FileNotFoundException("apk outside update cache");
            }
        } catch (IOException error) {
            throw new FileNotFoundException("invalid apk path");
        }
        if (!target.isFile()) {
            throw new FileNotFoundException("apk not found");
        }
        return ParcelFileDescriptor.open(target, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        return null;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException();
    }
}

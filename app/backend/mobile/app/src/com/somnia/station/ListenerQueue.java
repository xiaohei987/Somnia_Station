package com.somnia.station;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import java.security.MessageDigest;
import java.security.SecureRandom;

/** Stores only notification identity hashes and normalized receipt clues. */
final class ListenerQueue extends SQLiteOpenHelper {
    ListenerQueue(Context context) { super(context, "payment_listener.db", null, 1); }
    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE active (notification_hash TEXT PRIMARY KEY, event_id TEXT NOT NULL)");
        db.execSQL("CREATE TABLE queue (event_id TEXT PRIMARY KEY, channel INTEGER NOT NULL, cents INTEGER NOT NULL)");
    }
    @Override public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) { }
    private static String hex(byte[] bytes) {
        StringBuilder out = new StringBuilder();
        for (byte b : bytes) out.append(String.format(java.util.Locale.US, "%02x", b & 255));
        return out.toString();
    }
    private static String hash(String key) throws Exception {
        return hex(MessageDigest.getInstance("SHA-256").digest(key.getBytes("UTF-8")));
    }
    synchronized boolean add(String notificationKey, int channel, long cents) throws Exception {
        String identity = hash(notificationKey);
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            try (Cursor cursor = db.rawQuery("SELECT event_id FROM active WHERE notification_hash=?", new String[]{identity})) {
                if (cursor.moveToFirst()) { db.setTransactionSuccessful(); return false; }
            }
            byte[] random = new byte[16]; new SecureRandom().nextBytes(random);
            String id = hex(random);
            ContentValues active = new ContentValues(); active.put("notification_hash", identity); active.put("event_id", id);
            db.insertOrThrow("active", null, active);
            ContentValues event = new ContentValues(); event.put("event_id", id); event.put("channel", channel); event.put("cents", cents);
            db.insertOrThrow("queue", null, event);
            db.setTransactionSuccessful();
            return true;
        } finally { db.endTransaction(); }
    }
    synchronized void removed(String notificationKey) {
        try { getWritableDatabase().delete("active", "notification_hash=?", new String[]{hash(notificationKey)}); }
        catch (Exception ignored) { }
    }
    synchronized void clearAll() {
        SQLiteDatabase db = getWritableDatabase(); db.beginTransaction();
        try { db.delete("queue", null, null); db.delete("active", null, null); db.setTransactionSuccessful(); }
        finally { db.endTransaction(); }
    }
}

package com.somnia.station;

import android.app.Notification;
import android.database.Cursor;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/** Android system listener. Raw notification contents are never persisted or uploaded. */
public final class PaymentNotificationService extends NotificationListenerService {
    private ScheduledExecutorService worker;
    private static volatile boolean connected;
    private static volatile PaymentNotificationService instance;
    static boolean isConnected() { return connected; }
    static void syncNow() {
        PaymentNotificationService current = instance;
        if (current != null && current.worker != null && !current.worker.isShutdown()) {
            try { current.worker.execute(new Runnable() { @Override public void run() { current.sync(); } }); }
            catch (java.util.concurrent.RejectedExecutionException ignored) { }
        }
    }
    private ListenerCredentials credentials;
    private ListenerQueue queue;

    @Override public void onCreate() {
        super.onCreate(); instance = this; credentials = new ListenerCredentials(this); queue = new ListenerQueue(this);
    }
    @Override public void onListenerConnected() {
        super.onListenerConnected(); instance = this; connected = true;
        ScheduledExecutorService pool = Executors.newSingleThreadScheduledExecutor();
        try {
            pool.scheduleWithFixedDelay(new Runnable() { @Override public void run() { sync(); } }, 0, 30, TimeUnit.SECONDS);
        } catch (java.util.concurrent.RejectedExecutionException ignored) {
            pool.shutdownNow();
            connected = false;
            return;
        }
        worker = pool;
    }
    @Override public void onListenerDisconnected() {
        connected = false;
        instance = null;
        final String base = credentials.base(), token = credentials.token();
        if (worker != null && !worker.isShutdown()) {
            try {
                worker.execute(new Runnable() { @Override public void run() {
                    try { if (!token.isEmpty()) ListenerHttp.post(base, "/payment-listener/disconnect", token, new JSONObject()); }
                    catch (Exception ignored) { }
                }});
            } catch (java.util.concurrent.RejectedExecutionException ignored) { }
            worker.shutdown();
        }
        worker = null;
        super.onListenerDisconnected();
    }
    @Override public void onDestroy() {
        connected = false;
        instance = null;
        if (worker != null) worker.shutdownNow();
        worker = null;
        if (queue != null) queue.close();
        super.onDestroy();
    }
    @Override public void onNotificationPosted(StatusBarNotification sbn) {
        if (!connected || credentials.token().isEmpty() || sbn == null) return;
        String pkg = sbn.getPackageName();
        if (!"com.tencent.mm".equals(pkg) && !"com.eg.android.AlipayGphone".equals(pkg)) return;
        Notification notification = sbn.getNotification();
        Bundle extras = notification == null ? null : notification.extras;
        if (extras == null) return;
        CharSequence title = extras.getCharSequence(Notification.EXTRA_TITLE);
        CharSequence text = extras.getCharSequence(Notification.EXTRA_TEXT);
        PaymentNotificationParser.Receipt receipt = PaymentNotificationParser.parse(pkg, title, text);
        if (receipt == null) {
            // Only payment-branded notifications are flagged; unrelated messages are ignored.
            if (title != null && ("微信支付".contentEquals(title) || "微信收款助手".contentEquals(title)
                    || ("支付宝".contentEquals(title) && text != null && text.toString().contains("收款")))) flagReview();
            return;
        }
        try {
            if (!queue.add(sbn.getKey(), receipt.channel, receipt.cents)) credentials.needsReview();
            if (worker != null) worker.execute(new Runnable() { @Override public void run() { sync(); } });
        } catch (Exception ignored) { flagReview(); }
    }
    private void flagReview() {
        credentials.needsReview();
        if (worker != null && !worker.isShutdown()) {
            try { worker.execute(new Runnable() { @Override public void run() { sync(); } }); }
            catch (java.util.concurrent.RejectedExecutionException ignored) { }
        }
    }
    @Override public void onNotificationRemoved(StatusBarNotification sbn) {
        if (sbn != null) queue.removed(sbn.getKey());
    }
    private void sync() {
        if (!connected) return;
        String token = credentials.token(), base = credentials.base();
        if (token.isEmpty() || !ListenerHttp.validBase(base)) return;
        try {
            ListenerHttp.Response heartbeat = ListenerHttp.post(base, "/payment-listener/heartbeat", token, new JSONObject().put("needsReview", credentials.review()));
            if (heartbeat.status != 200 || heartbeat.json.optInt("code", -1) != 0 || !connected || !token.equals(credentials.token())) return;
            if (credentials.review()) return;
            while (connected && !credentials.review() && token.equals(credentials.token())) {
                String id; int channel; long cents;
                try (Cursor cursor = queue.getReadableDatabase().rawQuery("SELECT event_id,channel,cents FROM queue ORDER BY rowid LIMIT 1", null)) {
                    if (!cursor.moveToFirst()) return;
                    id = cursor.getString(0); channel = cursor.getInt(1); cents = cursor.getLong(2);
                }
                JSONObject body = new JSONObject().put("eventId", id).put("channel", channel).put("amountCents", cents);
                ListenerHttp.Response result = ListenerHttp.post(base, "/payment-listener/events", token, body);
                if (result.status != 200 || result.json.optInt("code", -1) != 0) { credentials.needsReview(); return; }
                queue.getWritableDatabase().delete("queue", "event_id=?", new String[]{id});
            }
        } catch (Exception ignored) { /* Retry with the same event ID after reconnect. */ }
    }
}

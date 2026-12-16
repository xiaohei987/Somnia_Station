package com.somnia.station;

import android.app.Notification;
import android.app.NotificationManager;
import android.content.ComponentName;
import android.content.Context;
import android.database.Cursor;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/** Android system listener. Raw notification contents are never persisted or uploaded. */
public final class PaymentNotificationService extends NotificationListenerService {
    private ScheduledExecutorService worker;
    private final Runnable syncTask = new Runnable() {
        @Override public void run() { sync(); }
    };
    private static volatile boolean connected;
    private static volatile PaymentNotificationService instance;
    static boolean isConnected() { return connected; }

    static boolean hasNotificationAccess(Context context) {
        ComponentName component = new ComponentName(context, PaymentNotificationService.class);
        if (Build.VERSION.SDK_INT >= 27) {
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            return manager != null && manager.isNotificationListenerAccessGranted(component);
        }
        String enabled = Settings.Secure.getString(context.getContentResolver(), "enabled_notification_listeners");
        if (enabled == null) return false;
        for (String name : enabled.split(":")) {
            if (component.equals(ComponentName.unflattenFromString(name))) return true;
        }
        return false;
    }

    static void requestConnection(Context context) {
        if (Build.VERSION.SDK_INT >= 24 && !isConnected() && hasNotificationAccess(context)) {
            try { requestRebind(new ComponentName(context, PaymentNotificationService.class)); }
            catch (SecurityException ignored) { /* Permission may have been revoked since the check. */ }
        }
    }

    static void syncNow() {
        PaymentNotificationService current = instance;
        if (current != null) current.enqueue(current.syncTask);
    }
    private ListenerCredentials credentials;
    private ListenerQueue queue;

    @Override public void onCreate() {
        super.onCreate();
        ServerTrust.init(this);
        credentials = new ListenerCredentials(this);
        queue = new ListenerQueue(this);
        worker = Executors.newSingleThreadScheduledExecutor();
        worker.scheduleWithFixedDelay(syncTask, 30, 30, TimeUnit.SECONDS);
        instance = this;
    }

    @Override public void onListenerConnected() {
        super.onListenerConnected();
        connected = true;
        enqueue(syncTask);
    }

    @Override public void onListenerDisconnected() {
        connected = false;
        final String base = credentials.base(), token = credentials.token();
        if (!token.isEmpty()) {
            enqueue(new Runnable() {
                @Override public void run() {
                    try { ListenerHttp.post(base, "/payment-listener/disconnect", token, new JSONObject()); }
                    catch (Exception ignored) { }
                }
            });
            final Context app = getApplicationContext();
            new Handler(Looper.getMainLooper()).postDelayed(new Runnable() {
                @Override public void run() {
                    if (!new ListenerCredentials(app).token().isEmpty()) requestConnection(app);
                }
            }, 2000);
        }
        super.onListenerDisconnected();
    }

    @Override public void onDestroy() {
        connected = false;
        instance = null;
        worker.shutdownNow();
        if (queue != null) queue.close();
        super.onDestroy();
    }

    private void enqueue(Runnable work) {
        try { worker.execute(work); }
        catch (RejectedExecutionException ignored) { }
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
            if (PaymentNotificationParser.needsReview(pkg, title, text)) flagReview();
            return;
        }
        try {
            if (!queue.add(sbn.getKey(), receipt.channel, receipt.cents)) credentials.needsReview();
            enqueue(syncTask);
        } catch (Exception ignored) { flagReview(); }
    }
    private void flagReview() {
        credentials.needsReview();
        enqueue(syncTask);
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

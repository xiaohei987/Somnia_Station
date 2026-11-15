package com.somnia.station;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** The device token is encrypted with a non-exportable Android Keystore key. */
final class ListenerCredentials {
    private static final String ALIAS = "somnia_payment_listener_v1";
    private final SharedPreferences prefs;
    ListenerCredentials(Context context) { prefs = context.getSharedPreferences("payment_listener", Context.MODE_PRIVATE); }
    private SecretKey key() throws Exception {
        if (Build.VERSION.SDK_INT < 23) throw new IllegalStateException("Android 6.0 required");
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        SecretKey existing = (SecretKey) store.getKey(ALIAS, null);
        if (existing != null) return existing;
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }
    void save(String base, String token, String deviceId) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        byte[] encrypted = cipher.doFinal(token.getBytes("UTF-8"));
        prefs.edit().putString("base", base).putString("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP))
                .putString("token", Base64.encodeToString(encrypted, Base64.NO_WRAP)).putString("device_id", deviceId).commit();
    }
    String base() { return prefs.getString("base", ""); }
    String deviceId() { return prefs.getString("device_id", ""); }
    String token() {
        try {
            String value = prefs.getString("token", "");
            if (value.isEmpty()) return "";
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(prefs.getString("iv", ""), Base64.NO_WRAP)));
            return new String(cipher.doFinal(Base64.decode(value, Base64.NO_WRAP)), "UTF-8");
        } catch (Exception ignored) { return ""; }
    }
    void clear() { prefs.edit().remove("base").remove("iv").remove("token").remove("device_id").commit(); }
    void needsReview() { prefs.edit().putBoolean("review", true).apply(); }
    boolean review() { return prefs.getBoolean("review", false); }
    void clearReview() { prefs.edit().remove("review").apply(); }
}

package com.somnia.station;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import org.json.JSONObject;

/** Listener traffic requires the platform's normal HTTPS certificate validation. */
final class ListenerHttp {
    static final class Response {
        final int status; final JSONObject json;
        Response(int status, JSONObject json) { this.status = status; this.json = json; }
    }
    static boolean validBase(String base) {
        try {
            URI uri = new URI(base);
            return "https".equalsIgnoreCase(uri.getScheme()) && uri.getHost() != null && uri.getUserInfo() == null
                    && uri.getQuery() == null && uri.getFragment() == null && (uri.getPath() == null || uri.getPath().isEmpty());
        } catch (Exception ignored) { return false; }
    }
    static Response post(String base, String path, String token, JSONObject body) throws Exception {
        if (!validBase(base)) throw new IllegalArgumentException("HTTPS required");
        HttpURLConnection connection = (HttpURLConnection) new URL(base + "/api/v1" + path).openConnection();
        if (connection instanceof javax.net.ssl.HttpsURLConnection) {
            javax.net.ssl.HttpsURLConnection https = (javax.net.ssl.HttpsURLConnection) connection;
            // 自签部署：构建时烘焙了证书指纹且目标是锁定服务器时改用锁定工厂（含系统回退），其余维持默认校验
            java.net.URI uri = new java.net.URI(base);
            int port = uri.getPort() == -1 ? 443 : uri.getPort();
            if (ServerTrust.active() && ServerTrust.pinnedHost(uri.getHost(), port)) {
                https.setSSLSocketFactory(ServerTrust.pinnedContext().getSocketFactory());
            }
        }
        connection.setInstanceFollowRedirects(false); connection.setConnectTimeout(8000); connection.setReadTimeout(12000);
        connection.setRequestMethod("POST"); connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        if (token != null) connection.setRequestProperty("Authorization", "Bearer " + token);
        try {
            try (OutputStream out = connection.getOutputStream()) { out.write(body.toString().getBytes("UTF-8")); }
            int status = connection.getResponseCode();
            InputStream in = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            if (in != null) try (InputStream input = in) {
                byte[] buffer = new byte[1024]; int n;
                while ((n = input.read(buffer)) != -1) {
                    if (bytes.size() + n > 65536) throw new IllegalStateException("response too large");
                    bytes.write(buffer, 0, n);
                }
            }
            return new Response(status, new JSONObject(bytes.toString("UTF-8")));
        } finally { connection.disconnect(); }
    }
}

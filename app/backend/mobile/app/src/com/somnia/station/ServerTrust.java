package com.somnia.station;

import android.net.http.SslCertificate;
import android.net.http.SslError;
import android.os.Bundle;

import java.io.ByteArrayInputStream;
import java.net.URI;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Locale;

import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/**
 * 无域名部署的"可信 HTTPS"信任锚（ADR app-0004 修订）。
 *
 * 构建脚本可把部署方自签证书的 SHA-256 指纹烘焙进 APK（default_server_cert_sha256）。
 * 锁定生效时，仅当请求目标与烘焙的 default_server_base 的 host:port 一致、
 * 且叶证书 DER 指纹完全匹配，才视为可信；其余地址一律维持系统默认证书校验。
 * 未烘焙指纹（正式 CA 部署）时全部走系统默认校验，行为不变。
 */
final class ServerTrust {

    private static volatile boolean initialized;
    private static volatile String pinnedHostPort = "";
    private static volatile String pinnedSha256 = "";
    private static volatile SSLContext pinnedContext;

    private ServerTrust() { }

    /** 幂等：MainActivity 与 PaymentNotificationService 启动时各调用一次。 */
    static synchronized void init(android.content.Context context) {
        if (initialized) return;
        initialized = true;
        String base = context.getString(R.string.default_server_base).trim();
        String pin = context.getString(R.string.default_server_cert_sha256).trim().toLowerCase(Locale.US);
        if (pin.isEmpty() || !ListenerHttp.validBase(base)) return;
        try {
            URI uri = new URI(base);
            int port = uri.getPort() == -1 ? 443 : uri.getPort();
            pinnedHostPort = uri.getHost() + ":" + port;
            pinnedSha256 = pin;
            pinnedContext = buildPinnedContext();
        } catch (Exception error) {
            pinnedHostPort = "";
            pinnedSha256 = "";
            pinnedContext = null;
        }
    }

    static boolean active() { return !pinnedSha256.isEmpty() && pinnedContext != null; }

    /** 该 host:port 是否为构建时锁定的服务器（443 缺省端口已归一化）。 */
    static boolean pinnedHost(String host, int port) {
        return active() && host != null && (host + ":" + port).equalsIgnoreCase(pinnedHostPort);
    }

    static boolean urlMatchesPinned(String url) {
        if (!active() || url == null) return false;
        try {
            URI uri = new URI(url);
            if (!"https".equalsIgnoreCase(uri.getScheme())) return false;
            int port = uri.getPort() == -1 ? 443 : uri.getPort();
            return pinnedHost(uri.getHost(), port);
        } catch (Exception error) { return false; }
    }

    /** 叶证书 DER 编码的 SHA-256，小写十六进制；任何异常返回空串（视为不匹配）。 */
    static String sha256Of(X509Certificate certificate) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded());
            StringBuilder hex = new StringBuilder(digest.length * 2);
            for (byte b : digest) hex.append(String.format(Locale.US, "%02x", b));
            return hex.toString();
        } catch (Exception error) { return ""; }
    }

    static boolean certMatchesPin(X509Certificate certificate) {
        return active() && certificate != null && sha256Of(certificate).equals(pinnedSha256);
    }

    /** WebView 路径：SslError 只带 SslCertificate，需先还原成 X509 再比对指纹。 */
    static boolean webViewErrorMatchesPinned(SslError error) {
        if (!active() || error == null || error.getCertificate() == null) return false;
        if (!urlMatchesPinned(error.getUrl())) return false;
        Bundle state = SslCertificate.saveState(error.getCertificate());
        byte[] der = state.getByteArray("x509-certificate");
        if (der == null) return false;
        try {
            X509Certificate certificate = (X509Certificate) CertificateFactory.getInstance("X.509")
                    .generateCertificate(new ByteArrayInputStream(der));
            return certMatchesPin(certificate);
        } catch (CertificateException error2) { return false; }
    }

    /** 供 HttpsURLConnection 使用的锁定工厂：叶证书指纹匹配即信任，否则回退系统校验。 */
    static SSLContext pinnedContext() { return pinnedContext; }

    private static SSLContext buildPinnedContext() throws Exception {
        TrustManagerFactory factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        factory.init((java.security.KeyStore) null);
        final X509TrustManager system = findX509(factory);
        if (system == null) throw new IllegalStateException("no system X509TrustManager");
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(null, new TrustManager[]{new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException {
                system.checkClientTrusted(chain, authType);
            }

            @Override public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException {
                // 锁定工厂只挂到锁定主机的连接上：叶证书指纹匹配即信任，否则走系统校验
                if (chain != null && chain.length > 0 && certMatchesPin(chain[0])) return;
                system.checkServerTrusted(chain, authType);
            }

            @Override public X509Certificate[] getAcceptedIssuers() { return system.getAcceptedIssuers(); }
        }}, null);
        return context;
    }

    private static X509TrustManager findX509(TrustManagerFactory factory) {
        for (TrustManager manager : factory.getTrustManagers()) {
            if (manager instanceof X509TrustManager) return (X509TrustManager) manager;
        }
        return null;
    }
}

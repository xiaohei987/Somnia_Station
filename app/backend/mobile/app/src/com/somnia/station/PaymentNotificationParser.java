package com.somnia.station;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Conservative parsing only. These examples are not validated against live notifications. */
final class PaymentNotificationParser {
    private static final String WECHAT = "com.tencent.mm";
    private static final String ALIPAY = "com.eg.android.AlipayGphone";
    private static final Pattern WECHAT_TEXT = Pattern.compile("^(?:微信支付|微信收款商业版)收款([0-9]{1,12})(?:\\.([0-9]{1,2}))?元$");
    private static final Pattern ALIPAY_TEXT = Pattern.compile("^成功收款([0-9]{1,12})(?:\\.([0-9]{1,2}))?元$");

    static final class Receipt {
        final int channel;
        final long cents;
        Receipt(int channel, long cents) { this.channel = channel; this.cents = cents; }
    }

    private PaymentNotificationParser() {}

    private static int channel(String pkg, CharSequence title) {
        if (title == null) return 0;
        if (WECHAT.equals(pkg) && ("微信支付".contentEquals(title) || "微信收款助手".contentEquals(title)
                || "微信收款商业版".contentEquals(title))) return 1;
        return ALIPAY.equals(pkg) && "支付宝".contentEquals(title) ? 2 : 0;
    }

    static boolean needsReview(String pkg, CharSequence title, CharSequence text) {
        if (channel(pkg, title) == 0 || text == null) return false;
        String body = text.toString();
        return body.contains("收款") || body.contains("收钱到账") || body.contains("通过扫码向你付款");
    }

    static Receipt parse(String pkg, CharSequence title, CharSequence text) {
        int channel = channel(pkg, title);
        if (channel == 0 || text == null || text.length() > 128) return null;
        Pattern pattern = channel == 1 ? WECHAT_TEXT : ALIPAY_TEXT;
        Matcher match = pattern.matcher(text.toString().trim());
        if (!match.matches()) return null;
        try {
            long whole = Long.parseLong(match.group(1));
            String fraction = match.group(2);
            long cents = whole * 100 + (fraction == null ? 0 : Integer.parseInt(fraction) * (fraction.length() == 1 ? 10 : 1));
            return cents > 0 ? new Receipt(channel, cents) : null;
        } catch (NumberFormatException ignored) {
            return null;
        }
    }
}

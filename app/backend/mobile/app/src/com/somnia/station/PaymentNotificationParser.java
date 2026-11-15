package com.somnia.station;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Conservative parsing only. These examples are not validated against live notifications. */
final class PaymentNotificationParser {
    private static final String WECHAT = "com.tencent.mm";
    private static final String ALIPAY = "com.eg.android.AlipayGphone";
    private static final Pattern WECHAT_TEXT = Pattern.compile("^微信支付收款([0-9]{1,12})(?:\\.([0-9]{1,2}))?元$");
    private static final Pattern ALIPAY_TEXT = Pattern.compile("^成功收款([0-9]{1,12})(?:\\.([0-9]{1,2}))?元$");

    static final class Receipt {
        final int channel;
        final long cents;
        Receipt(int channel, long cents) { this.channel = channel; this.cents = cents; }
    }

    private PaymentNotificationParser() {}

    static Receipt parse(String pkg, CharSequence title, CharSequence text) {
        if (pkg == null || title == null || text == null || text.length() > 128) return null;
        Pattern pattern;
        int channel;
        if (WECHAT.equals(pkg) && ("微信支付".contentEquals(title) || "微信收款助手".contentEquals(title))) {
            pattern = WECHAT_TEXT;
            channel = 1;
        } else if (ALIPAY.equals(pkg) && "支付宝".contentEquals(title)) {
            pattern = ALIPAY_TEXT;
            channel = 2;
        } else return null;
        Matcher match = pattern.matcher(text);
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

package com.somnia.station;

public final class PaymentNotificationParserTest {
    public static void main(String[] args) {
        check("com.tencent.mm", "微信支付", "微信支付收款12.3元", 1, 1230);
        check("com.tencent.mm", "微信收款商业版", "微信收款商业版收款8.05元 ", 1, 805);
        check("com.eg.android.AlipayGphone", "支付宝", "成功收款0.01元", 2, 1);
        reject("other", "微信支付", "微信支付收款12.3元");
        reject("com.tencent.mm", "好友", "微信支付收款12.3元");
        reject("com.tencent.mm", "微信支付", "退款微信支付收款12.3元");
        reject("com.tencent.mm", "微信支付", "微信支付收款1.234元");
        reject("com.tencent.mm", "微信支付", "微信支付收款0元");
        reject("com.tencent.mm", "微信支付", "微信支付收款1元，付款人张三");
        reject("com.eg.android.AlipayGphone", "支付宝", "余额12元成功收款1元");
        checkReview("com.tencent.mm", "微信支付", "微信支付消费12.3元", false);
        checkReview("com.tencent.mm", "微信支付", "微信支付收款12.345元", true);
        checkReview("com.tencent.mm", "微信收款商业版", "有一笔收款待查看", true);
        checkReview("com.eg.android.AlipayGphone", "支付宝", "某顾客通过扫码向你付款", true);
        checkReview("other", "微信支付", "微信支付收款12.3元", false);
        checkReview("com.tencent.mm", "好友", "微信支付收款12.3元", false);
        System.out.println("Parser checks passed");
    }
    static void check(String pkg, String title, String text, int channel, long cents) {
        PaymentNotificationParser.Receipt r = PaymentNotificationParser.parse(pkg, title, text);
        if (r == null || r.channel != channel || r.cents != cents) throw new AssertionError();
    }
    static void reject(String pkg, String title, String text) {
        if (PaymentNotificationParser.parse(pkg, title, text) != null) throw new AssertionError();
    }
    static void checkReview(String pkg, String title, String text, boolean expected) {
        if (PaymentNotificationParser.needsReview(pkg, title, text) != expected) throw new AssertionError();
    }
}

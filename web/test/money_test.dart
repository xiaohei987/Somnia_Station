import 'package:flutter_test/flutter_test.dart';
import 'package:somnia_station_web/core/money.dart';

void main() {
  group('formatFen（金额整数分格式化，无浮点误差，F-W003）', () {
    test('整元不带小数', () {
      expect(formatFen(0), '¥0');
      expect(formatFen(100), '¥1');
      expect(formatFen(5800), '¥58');
    });

    test('带分位补零', () {
      expect(formatFen(5850), '¥58.50');
      expect(formatFen(585), '¥5.85');
      expect(formatFen(5), '¥0.05');
    });

    test('大额与边界（int 纯整除，无浮点累积误差）', () {
      expect(formatFen(123456), '¥1234.56');
      expect(formatFen(999999999), '¥9999999.99');
      expect(formatFen(1), '¥0.01');
    });
  });
}

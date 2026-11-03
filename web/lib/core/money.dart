/// 金额展示工具。
///
/// 全链路金额为**整数（分）**（AGENTS.md 数据约定），本文件是唯一的展示层格式化出口：
/// 仅做整除与补零，不引入任何浮点运算。
String formatFen(int fen) {
  final yuan = fen ~/ 100;
  final cents = fen % 100;
  if (cents == 0) return '¥$yuan';
  return '¥$yuan.${cents.toString().padLeft(2, '0')}';
}

import 'package:flutter/material.dart';

/// 数量步进器：− 数量 +；数量为 1 时点 − 由调用方决定移除（F-W006）。
class QtyStepper extends StatelessWidget {
  const QtyStepper({
    super.key,
    required this.quantity,
    required this.onIncrement,
    required this.onDecrement,
    this.incrementDisabled = false,
  });

  final int quantity;
  final VoidCallback onIncrement;
  final VoidCallback onDecrement;
  final bool incrementDisabled;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        _roundButton(
          icon: Icons.remove,
          onTap: onDecrement,
          color: Colors.deepOrange,
        ),
        SizedBox(width: 24, child: Text('$quantity', textAlign: TextAlign.center)),
        _roundButton(
          icon: Icons.add,
          onTap: incrementDisabled ? null : onIncrement,
          color: Colors.deepOrange,
        ),
      ],
    );
  }

  Widget _roundButton({
    required IconData icon,
    required Color color,
    VoidCallback? onTap,
  }) {
    return GestureDetector(
      onTap: onTap,
      child: Container(
        width: 22,
        height: 22,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          border: Border.all(color: color),
          color: onTap == null ? Colors.grey.shade200 : Colors.white,
        ),
        child: Icon(icon, size: 14, color: onTap == null ? Colors.grey : color),
      ),
    );
  }
}

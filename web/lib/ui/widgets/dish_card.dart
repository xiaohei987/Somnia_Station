import 'package:flutter/material.dart';

import '../../core/money.dart';
import '../../features/menu/menu_models.dart';

/// 菜品卡片（F-W003）：图 / 名 / 价 / 月销；售罄整体置灰 + 标注，点击「+」无效。
class DishCard extends StatelessWidget {
  const DishCard({
    super.key,
    required this.dish,
    required this.onAdd,
    required this.onOpenDetail,
  });

  final Dish dish;
  final VoidCallback onAdd;
  final VoidCallback onOpenDetail;

  @override
  Widget build(BuildContext context) {
    final soldout = dish.isSoldout;
    return Opacity(
      opacity: soldout ? 0.55 : 1,
      child: Card(
        margin: EdgeInsets.zero,
        elevation: 0,
        color: Colors.white,
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onOpenDetail,
          child: SizedBox(
            height: 92,
            child: Row(
              children: [
                _DishImage(image: dish.image, soldout: soldout),
                const SizedBox(width: 10),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 10),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          dish.name,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
                        ),
                        if (dish.description.isNotEmpty)
                          Padding(
                            padding: const EdgeInsets.only(top: 2),
                            child: Text(
                              dish.description,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                            ),
                          ),
                        const Spacer(),
                        Row(
                          children: [
                            Text(
                              formatFen(dish.price),
                              style: TextStyle(
                                fontSize: 15,
                                fontWeight: FontWeight.bold,
                                color: soldout ? Colors.grey : Colors.deepOrange,
                              ),
                            ),
                            const SizedBox(width: 8),
                            if (dish.monthlySales != null)
                              Text('月销 ${dish.monthlySales}',
                                  style: TextStyle(fontSize: 11, color: Colors.grey.shade600)),
                            const Spacer(),
                            if (dish.hasSpecs && !soldout)
                              Text('选规格', style: TextStyle(fontSize: 11, color: Colors.grey.shade600)),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
                _AddButton(dishId: dish.id, soldout: soldout, onTap: onAdd),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// 图片：懒加载（进入视口才请求）+ 失败 / 空 URL 占位（F-W003）。
class _DishImage extends StatelessWidget {
  const _DishImage({required this.image, required this.soldout});

  final String image;
  final bool soldout;

  @override
  Widget build(BuildContext context) {
    Widget child;
    if (image.isEmpty) {
      child = const ColoredBox(
        color: Color(0xFFF0F0F0),
        child: Center(child: Icon(Icons.restaurant, color: Colors.grey)),
      );
    } else {
      child = Image.network(
        image,
        fit: BoxFit.cover,
        errorBuilder: (_, __, ___) => const ColoredBox(
          color: Color(0xFFF0F0F0),
          child: Center(child: Icon(Icons.broken_image, color: Colors.grey)),
        ),
      );
    }
    return SizedBox(
      width: 92,
      height: 92,
      child: Stack(
        fit: StackFit.expand,
        children: [
          child,
          if (soldout)
            const ColoredBox(
              color: Color(0x66000000),
              child: Center(
                child: Text('售罄',
                    style: TextStyle(color: Colors.white, fontWeight: FontWeight.bold)),
              ),
            ),
        ],
      ),
    );
  }
}

class _AddButton extends StatelessWidget {
  const _AddButton({required this.dishId, required this.soldout, required this.onTap});

  final String dishId;
  final bool soldout;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(10),
      child: GestureDetector(
        key: ValueKey('add_$dishId'),
        onTap: soldout ? null : onTap,
        child: Container(
          width: 26,
          height: 26,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: soldout ? Colors.grey.shade300 : Colors.deepOrange,
          ),
          child: Icon(Icons.add, size: 18, color: soldout ? Colors.grey : Colors.white),
        ),
      ),
    );
  }
}

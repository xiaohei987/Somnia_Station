/// 菜单模型（接口文档 menu.md）。一次性拉取，客户端本地组织展示与搜索。
class MenuData {
  const MenuData({required this.categories, required this.dishById});

  final List<MenuCategory> categories;
  final Map<String, Dish> dishById;

  bool get isEmpty => categories.every((c) => c.dishes.isEmpty);

  static MenuData fromJson(Map<String, dynamic> json) {
    final categories = (json['categories'] as List)
        .map((e) => MenuCategory.fromJson(e as Map<String, dynamic>))
        .toList()
      ..sort((a, b) => a.sort.compareTo(b.sort));
    final dishById = <String, Dish>{};
    for (final category in categories) {
      for (final dish in category.dishes) {
        dishById[dish.id] = dish;
      }
    }
    return MenuData(categories: categories, dishById: dishById);
  }
}

class MenuCategory {
  const MenuCategory({
    required this.id,
    required this.name,
    required this.sort,
    required this.dishes,
  });

  final String id;
  final String name;
  final int sort;
  final List<Dish> dishes;

  factory MenuCategory.fromJson(Map<String, dynamic> json) => MenuCategory(
        id: json['id'] as String,
        name: json['name'] as String,
        sort: (json['sort'] as num).toInt(),
        dishes: (json['dishes'] as List)
            .map((e) => Dish.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

/// 菜品状态：`on` 在售 / `soldout` 售罄（`off` 已下架不会出现在顾客菜单）。
class Dish {
  const Dish({
    required this.id,
    required this.name,
    required this.price,
    required this.image,
    required this.description,
    required this.monthlySales,
    required this.status,
    required this.specs,
    required this.skus,
  });

  final String id;
  final String name;

  /// 基准价，整数（分）。多规格菜品实际单价 = 基准价 + Σ(所选选项差价)。
  final int price;
  final String image;
  final String description;
  final int? monthlySales;
  final String status;

  /// 规格组；null / 空表示无规格菜品（F-W014）。
  final List<SpecGroup>? specs;

  /// 当前可售的规格组合；不可售组合不返回（面板中对应组合置灰不可选）。
  final List<Sku>? skus;

  bool get isSoldout => status == 'soldout';
  bool get hasSpecs => specs != null && specs!.isNotEmpty;

  /// 按已选选项集合匹配可售组合（F-W014：选择映射到 skuId）。
  Sku? matchSku(Set<String> selectedOptionIds) {
    final skus = this.skus;
    if (skus == null) return null;
    for (final sku in skus) {
      if (sku.optionIds.length == selectedOptionIds.length &&
          sku.optionIds.toSet().containsAll(selectedOptionIds)) {
        return sku;
      }
    }
    return null;
  }

  factory Dish.fromJson(Map<String, dynamic> json) => Dish(
        id: json['id'] as String,
        name: json['name'] as String,
        price: (json['price'] as num).toInt(),
        image: (json['image'] ?? '') as String,
        description: (json['description'] ?? '') as String,
        monthlySales: (json['monthlySales'] as num?)?.toInt(),
        status: json['status'] as String,
        specs: (json['specs'] as List?)
            ?.map((e) => SpecGroup.fromJson(e as Map<String, dynamic>))
            .toList(),
        skus: (json['skus'] as List?)
            ?.map((e) => Sku.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class SpecGroup {
  const SpecGroup({
    required this.groupId,
    required this.name,
    required this.required,
    required this.options,
  });

  final String groupId;
  final String name;
  final bool required;
  final List<SpecOption> options;

  factory SpecGroup.fromJson(Map<String, dynamic> json) => SpecGroup(
        groupId: json['groupId'] as String,
        name: json['name'] as String,
        required: json['required'] as bool? ?? false,
        options: (json['options'] as List)
            .map((e) => SpecOption.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class SpecOption {
  const SpecOption({
    required this.id,
    required this.name,
    required this.priceDelta,
  });

  final String id;
  final String name;

  /// 差价，整数（分），可为 0。
  final int priceDelta;

  factory SpecOption.fromJson(Map<String, dynamic> json) => SpecOption(
        id: json['id'] as String,
        name: json['name'] as String,
        priceDelta: (json['priceDelta'] as num? ?? 0).toInt(),
      );
}

/// 销售单元：「菜品 + 规格组合」，下单时作为 items[].skuId。
class Sku {
  const Sku({required this.skuId, required this.optionIds, required this.price});

  final String skuId;
  final List<String> optionIds;

  /// 该组合实际单价（基准价 + Σ差价），整数（分），服务端计算。
  final int price;

  factory Sku.fromJson(Map<String, dynamic> json) => Sku(
        skuId: json['skuId'] as String,
        optionIds: (json['optionIds'] as List).cast<String>(),
        price: (json['price'] as num).toInt(),
      );
}

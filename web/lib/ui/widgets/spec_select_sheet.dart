import 'package:flutter/material.dart';

import '../../core/money.dart';
import '../../core/theme/tokens.dart';
import '../../features/menu/menu_models.dart';
import 'dish_image.dart';

/// 规格选择面板（F-W014）：必选组全部选定才可加购；单价实时按差价计算。
/// 圆角与拖拽把手由 appTheme.bottomSheetTheme 统一提供。
Future<void> showSpecSelectSheet(
  BuildContext context,
  Dish dish, {
  required void Function(Sku sku) onAdd,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => SpecSelectSheet(dish: dish, onAdd: onAdd),
  );
}

class SpecSelectSheet extends StatefulWidget {
  const SpecSelectSheet({super.key, required this.dish, required this.onAdd});

  final Dish dish;
  final void Function(Sku sku) onAdd;

  @override
  State<SpecSelectSheet> createState() => _SpecSelectSheetState();
}

class _SpecSelectSheetState extends State<SpecSelectSheet> {
  final Map<String, String> _selected = {}; // groupId -> optionId

  Dish get _dish => widget.dish;

  bool get _requiredSatisfied {
    for (final group in _dish.specs ?? const <SpecGroup>[]) {
      if (group.required && _selected[group.groupId] == null) return false;
    }
    return true;
  }

  /// 当前实付单价 = 基准价 + Σ(已选选项差价)（整数分，展示用）。
  int get _currentPriceFen {
    var price = _dish.price;
    for (final group in _dish.specs ?? const <SpecGroup>[]) {
      final optionId = _selected[group.groupId];
      if (optionId == null) continue;
      for (final option in group.options) {
        if (option.id == optionId) price += option.priceDelta;
      }
    }
    return price;
  }

  /// 选项在「当前已选前缀」下是否存在可售组合（不可售组合置灰不可选，F-W014）。
  bool _optionAvailable(SpecGroup group, SpecOption option) {
    final skus = _dish.skus;
    if (skus == null || skus.isEmpty) return false;
    final probe = Map<String, String>.of(_selected)..[group.groupId] = option.id;
    final chosenByGroup = probe.values.toSet();
    return skus.any((sku) => chosenByGroup.every(sku.optionIds.contains));
  }

  Sku? get _matchedSku => _dish.matchSku(_selected.values.toSet());

  @override
  Widget build(BuildContext context) {
    final matched = _requiredSatisfied ? _matchedSku : null;
    final canAdd = matched != null;

    return SafeArea(
      child: Padding(
        padding: EdgeInsets.only(
          bottom: MediaQuery.of(context).viewInsets.bottom,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // 头部：缩略图 + 名称 + 实时价格（价格全文仅此一处）。
            Padding(
              padding: const EdgeInsets.fromLTRB(
                  AppSpacing.lg, AppSpacing.xs, AppSpacing.lg, AppSpacing.sm),
              child: Row(
                children: [
                  SizedBox(
                    width: 56,
                    height: 56,
                    child: DishImage(
                      image: _dish.image,
                      borderRadius: BorderRadius.circular(AppRadius.md),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.md),
                  Expanded(
                    child: Text(
                      _dish.name,
                      style: const TextStyle(
                          fontSize: 17,
                          fontWeight: FontWeight.bold,
                          color: AppColors.textPrimary),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.sm),
                  Text(
                    formatFen(_currentPriceFen),
                    style: const TextStyle(
                        fontSize: 19,
                        fontWeight: FontWeight.bold,
                        color: AppColors.brand),
                  ),
                ],
              ),
            ),
            for (final group in _dish.specs ?? const <SpecGroup>[]) _groupSection(group),
            Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: FilledButton(
                onPressed: canAdd
                    ? () {
                        // 先收起面板，再执行调用方的加购回调
                        // （详情页回调随后 pop 返回菜单页，F-W005）。
                        Navigator.of(context).pop();
                        widget.onAdd(matched);
                      }
                    : null,
                style: FilledButton.styleFrom(
                  padding: const EdgeInsets.symmetric(vertical: 14),
                ),
                child: Text(canAdd
                    ? '加入购物车'
                    : '请先选择${_missingGroupNames()}'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _missingGroupNames() {
    final missing = <String>[];
    for (final group in _dish.specs ?? const <SpecGroup>[]) {
      if (group.required && _selected[group.groupId] == null) missing.add(group.name);
    }
    return missing.join('、');
  }

  Widget _groupSection(SpecGroup group) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(
          AppSpacing.lg, AppSpacing.sm, AppSpacing.lg, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(group.name,
                  style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w600,
                      color: AppColors.textPrimary)),
              if (group.required)
                const Text('（必选）',
                    style: TextStyle(
                        fontSize: 12, color: AppColors.textTertiary)),
            ],
          ),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.sm,
            runSpacing: AppSpacing.sm,
            children: [
              for (final option in group.options)
                _OptionChip(
                  label: option.priceDelta == 0
                      ? option.name
                      : '${option.name}（+${formatFen(option.priceDelta)}）',
                  selected: _selected[group.groupId] == option.id,
                  disabled: !_optionAvailable(group, option),
                  onTap: () => setState(() {
                    if (_selected[group.groupId] == option.id) {
                      _selected.remove(group.groupId);
                    } else {
                      _selected[group.groupId] = option.id;
                    }
                  }),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _OptionChip extends StatelessWidget {
  const _OptionChip({
    required this.label,
    required this.selected,
    required this.disabled,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final bool disabled;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    // 选中态 = 浅橙底 + 橙字（替换此前 secondaryContainer 默认色，
    // 与全 app 橙色主色统一）；不可售组合置灰禁选（F-W014）。
    return Opacity(
      opacity: disabled ? 0.35 : 1,
      child: ChoiceChip(
        label: Text(label),
        selected: selected,
        showCheckmark: false,
        onSelected: disabled ? null : (_) => onTap(),
        selectedColor: AppColors.brandSoft,
        side: BorderSide(
          color: selected ? AppColors.brand : AppColors.divider,
        ),
        labelStyle: TextStyle(
          fontSize: 13,
          fontWeight: selected ? FontWeight.w600 : FontWeight.normal,
          color: disabled
              ? AppColors.textTertiary
              : (selected ? AppColors.brandOnSoft : AppColors.textPrimary),
        ),
      ),
    );
  }
}

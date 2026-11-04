"""规格配置校验与服务端计价；订单保存成交时快照。"""
from __future__ import annotations

import json

from .errors import ApiError, E_PARAM


def validate(specs, skus, base_price):
    groups = {}
    option_to_group = {}
    for group in specs:
        gid = group['groupId']
        if gid in groups:
            raise ApiError(E_PARAM, '规格组编号重复')
        groups[gid] = group
        for option in group['options']:
            if option['id'] in option_to_group:
                raise ApiError(E_PARAM, '规格选项编号重复')
            option_to_group[option['id']] = (gid, option)
    if not specs and skus:
        raise ApiError(E_PARAM, '无规格菜品不能配置规格组合')
    seen_ids, seen_combinations = set(), set()
    result = []
    for sku in skus:
        sku_id = sku['skuId']
        ids = sku['optionIds']
        if sku_id in seen_ids or len(ids) != len(set(ids)):
            raise ApiError(E_PARAM, '规格组合编号或选项重复')
        seen_ids.add(sku_id)
        chosen = {}
        for option_id in ids:
            if option_id not in option_to_group:
                raise ApiError(E_PARAM, '规格组合包含不存在的选项')
            gid, option = option_to_group[option_id]
            if gid in chosen:
                raise ApiError(E_PARAM, '同一规格组只能选择一项')
            chosen[gid] = option
        if any(g['required'] and gid not in chosen for gid, g in groups.items()):
            raise ApiError(E_PARAM, '规格组合缺少必选项')
        key = frozenset(ids)
        if key in seen_combinations:
            raise ApiError(E_PARAM, '规格组合重复')
        seen_combinations.add(key)
        price = base_price + sum(option['priceDelta'] for option in chosen.values())
        if price < 0:
            raise ApiError(E_PARAM, '规格组合价格不能为负')
        result.append({'skuId': sku_id, 'optionIds': ids, 'price': price,
                       'names': [chosen[gid]['name'] for gid in groups if gid in chosen]})
    return result


def for_dish(row):
    groups = json.loads(row['specs_json'])
    skus = json.loads(row['skus_json'])
    return groups, validate(groups, skus, row['price_cents'])

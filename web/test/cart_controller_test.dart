import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:somnia_station_web/core/storage/local_store.dart';
import 'package:somnia_station_web/features/cart/cart_controller.dart';
import 'package:somnia_station_web/features/cart/cart_models.dart';
import 'package:somnia_station_web/features/menu/menu_models.dart';

Dish _dish(String id, {String? name, int price = 1000}) => Dish(
      id: id,
      name: name ?? '菜品$id',
      price: price,
      image: '',
      description: '',
      monthlySales: 1,
      status: 'on',
      specs: null,
      skus: null,
    );

Sku _sku(String dishId, String skuId, int price) =>
    Sku(skuId: skuId, optionIds: ['$dishId-o1', '$dishId-o2'], price: price);

Future<ProviderContainer> _container() async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(overrides: [
    sharedPrefsProvider.overrideWithValue(prefs),
  ]);
  addTearDown(container.dispose);
  return container;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('刷新菜单后价格须确认，删除的菜品保留但不可售', () async {
    final c = await _container();
    final controller = c.read(cartProvider('t1').notifier);
    controller.add(_dish('d1', price: 1000), null);
    final changed = _dish('d1', price: 1200);
    controller.syncWithMenu(MenuData(categories: const [], dishById: {'d1': changed}));
    var line = c.read(cartProvider('t1')).lines.single;
    expect(line.unitPrice, 1000);
    expect(line.pendingPrice, 1200);
    controller.increment(line.key);
    expect(c.read(cartProvider('t1')).lines.single.quantity, 1);
    controller.confirmPrice(line.key);
    line = c.read(cartProvider('t1')).lines.single;
    expect(line.unitPrice, 1200);
    expect(line.pendingPrice, isNull);
    controller.syncWithMenu(const MenuData(categories: [], dishById: {}));
    expect(c.read(cartProvider('t1')).lines.single.soldOut, isTrue);
  });

  test('改价导致 SKU 编号更新时按选项匹配并确认新价', () async {
    final c = await _container();
    final controller = c.read(cartProvider('t1').notifier);
    final original = Dish(id: 'd1', name: '菜品', price: 1000, image: '', description: '', monthlySales: 1, status: 'on',
      specs: const [SpecGroup(groupId: 'g', name: '辣度', required: true, options: [SpecOption(id: 'hot', name: '辣', priceDelta: 0)])],
      skus: const [Sku(skuId: 'old', optionIds: ['hot'], price: 1000)]);
    controller.add(original, const Sku(skuId: 'old', optionIds: ['hot'], price: 1000));
    final updated = Dish(id: 'd1', name: '菜品', price: 1200, image: '', description: '', monthlySales: 1, status: 'on',
      specs: const [SpecGroup(groupId: 'g', name: '辣度', required: true, options: [SpecOption(id: 'hot', name: '辣', priceDelta: 0)])],
      skus: const [Sku(skuId: 'new', optionIds: ['hot'], price: 1200)]);
    controller.syncWithMenu(MenuData(categories: const [], dishById: {'d1': updated}));
    var line = c.read(cartProvider('t1')).lines.single;
    expect(line.soldOut, isFalse);
    expect(line.pendingPrice, 1200);
    expect(line.pendingSkuId, 'new');
    controller.confirmPrice(line.key);
    line = c.read(cartProvider('t1')).lines.single;
    expect(line.skuId, 'new');
    expect(line.unitPrice, 1200);
  });

  test('规格选项失效时保留购物车行并禁止增加', () async {
    final c = await _container();
    final controller = c.read(cartProvider('t1').notifier);
    final original = Dish(id: 'd1', name: '菜品', price: 1000, image: '', description: '', monthlySales: 1, status: 'on',
      specs: const [SpecGroup(groupId: 'g', name: '辣度', required: true, options: [SpecOption(id: 'hot', name: '辣', priceDelta: 0)])],
      skus: const [Sku(skuId: 'old', optionIds: ['hot'], price: 1000)]);
    controller.add(original, original.skus!.single);
    final updated = Dish(id: 'd1', name: '菜品', price: 1000, image: '', description: '', monthlySales: 1, status: 'on',
      specs: const [SpecGroup(groupId: 'g', name: '辣度', required: true, options: [SpecOption(id: 'mild', name: '微辣', priceDelta: 0)])],
      skus: const [Sku(skuId: 'new', optionIds: ['mild'], price: 1000)]);
    controller.syncWithMenu(MenuData(categories: const [], dishById: {'d1': updated}));
    final line = c.read(cartProvider('t1')).lines.single;
    expect(line.soldOut, isTrue);
    controller.increment(line.key);
    expect(c.read(cartProvider('t1')).lines.single.quantity, 1);
  });

  test('加购合并：同菜品同 sku 累加，不同 sku 分行（F-W006 / F-W014）', () async {
    final c = await _container();
    final dish = Dish(
      id: 'd1',
      name: '水煮鱼',
      price: 5800,
      image: '',
      description: '',
      monthlySales: null,
      status: 'on',
      specs: null,
      skus: null,
    );
    final small = _sku('d1', 'd1-small', 5800);
    final large = _sku('d1', 'd1-large', 6300);

    c.read(cartProvider('t1').notifier).add(dish, small);
    c.read(cartProvider('t1').notifier).add(dish, small);
    c.read(cartProvider('t1').notifier).add(dish, large);

    final cart = c.read(cartProvider('t1'));
    expect(cart.lines.length, 2); // 不同规格分行
    expect(cart.lines[0].quantity, 2); // 相同规格累加
    expect(cart.lines[0].unitPrice, 5800);
    expect(cart.lines[1].quantity, 1);
    expect(cart.lines[1].unitPrice, 6300);
    expect(cart.totalFen, 5800 * 2 + 6300);
    expect(cart.totalCount, 3);
  });

  test('增减与移除：数量为 1 时点 − 移除；清空回空态（F-W006）', () async {
    final c = await _container();
    final dish = _dish('d1');
    final controller = c.read(cartProvider('t1').notifier);

    controller.add(dish, null);
    final key = c.read(cartProvider('t1')).lines.single.key;
    controller.increment(key);
    expect(c.read(cartProvider('t1')).lines.single.quantity, 2);

    controller.decrement(key);
    expect(c.read(cartProvider('t1')).lines.single.quantity, 1);

    controller.decrement(key); // 1 时再点 − → 移除
    expect(c.read(cartProvider('t1')).isEmpty, isTrue);

    controller.add(dish, null);
    controller.clear();
    expect(c.read(cartProvider('t1')).isEmpty, isTrue);
  });

  test('数量上限 99（F-W006）', () async {
    final c = await _container();
    final dish = _dish('d1');
    final controller = c.read(cartProvider('t1').notifier);
    controller.add(dish, null);
    final key = c.read(cartProvider('t1')).lines.single.key;
    for (var i = 0; i < 200; i++) {
      controller.increment(key);
    }
    expect(c.read(cartProvider('t1')).lines.single.quantity, 99);
  });

  test('合计为整数分计算，无浮点误差（F-W006）', () async {
    final c = await _container();
    final a = _dish('a', price: 5);
    final b = _dish('b', price: 19);
    final controller = c.read(cartProvider('t1').notifier);
    controller.add(a, null);
    controller.add(b, null);
    controller.increment(c.read(cartProvider('t1')).lines[1].key);
    final cart = c.read(cartProvider('t1'));
    expect(cart.totalFen, 5 + 19 * 2); // 纯整数
  });

  test('本地持久化与 30 分钟过期（ADR-0003 D4 / F-W001）', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final store = LocalStore(prefs);

    final lines = [CartLine.fromDish(_dish('d1'), null)];
    await store.writeCart('t1', lines, DateTime.now());
    expect(store.readCart('t1', DateTime.now()), hasLength(1));

    // 同一桌台 30 分钟内保留（原样）。
    final withinTtl = DateTime.now().add(const Duration(minutes: 29));
    expect(store.readCart('t1', withinTtl), hasLength(1));

    // 超过 30 分钟 → 清空。
    final beyondTtl = DateTime.now().add(const Duration(minutes: 31));
    expect(store.readCart('t1', beyondTtl), isEmpty);

    // 不同桌台相互隔离。
    expect(store.readCart('t2', DateTime.now()), isEmpty);
  });

  test('售罄联动：菜单刷新后行内标注且禁止增加（F-W006）', () async {
    final c = await _container();
    final dish = _dish('d1');
    final controller = c.read(cartProvider('t1').notifier);
    controller.add(dish, null);
    final key = c.read(cartProvider('t1')).lines.single.key;

    final soldoutMenu = MenuData(
      categories: const [],
      dishById: {
        'd1': Dish(
          id: 'd1', name: '菜品d1', price: 1000, image: '',
          description: '', monthlySales: 1, status: 'soldout',
          specs: null, skus: null,
        ),
      },
    );
    controller.syncWithMenu(soldoutMenu);
    final line = c.read(cartProvider('t1')).lines.single;
    expect(line.soldOut, isTrue);
    expect(c.read(cartProvider('t1')).hasSoldOut, isTrue);

    controller.increment(key); // 售罄禁止增加
    expect(c.read(cartProvider('t1')).lines.single.quantity, 1);
  });

  test('菜品下架后阻止增加，重新上架后恢复', () async {
    final c = await _container();
    final dish = _dish('d1');
    final controller = c.read(cartProvider('t1').notifier);
    controller.add(dish, null);
    final key = c.read(cartProvider('t1')).lines.single.key;
    controller.syncWithMenu(const MenuData(categories: [], dishById: {}));
    expect(c.read(cartProvider('t1')).hasSoldOut, isTrue);
    controller.increment(key);
    expect(c.read(cartProvider('t1')).lines.single.quantity, 1);
    controller.syncWithMenu(MenuData(categories: const [], dishById: {'d1': dish}));
    expect(c.read(cartProvider('t1')).hasSoldOut, isFalse);
  });
}

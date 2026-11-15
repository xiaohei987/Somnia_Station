import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:somnia_station_web/features/menu/menu_providers.dart';

class PendingAdapter implements HttpClientAdapter {
  final pending = <Completer<ResponseBody>>[];
  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<Uint8List>? stream, Future<void>? cancelFuture) {
    final completer = Completer<ResponseBody>();
    pending.add(completer);
    return completer.future;
  }
  @override
  void close({bool force = false}) {}
}

ResponseBody menu(String name) => ResponseBody.fromString(jsonEncode({
  'categories': [{'id':'c', 'name':name, 'sort':0, 'dishes':[]}]
}), 200, headers: {Headers.contentTypeHeader:[Headers.jsonContentType]});

void main() {
  test('concurrent menu requests share one response, then refresh anew', () async {
    final adapter = PendingAdapter();
    final dio = Dio()..httpClientAdapter = adapter;
    final repository = MenuRepository(dio);
    final first = repository.getMenu('t1');
    final second = repository.getMenu('t1');
    while (adapter.pending.isEmpty) {
      await Future<void>.delayed(const Duration(milliseconds: 1));
    }
    expect(adapter.pending.length, 1);
    adapter.pending[0].complete(menu('old'));
    expect(identical(await first, await second), isTrue);
    final third = repository.getMenu('t1');
    while (adapter.pending.length < 2) {
      await Future<void>.delayed(const Duration(milliseconds: 1));
    }
    adapter.pending[1].complete(menu('new'));
    final latest = await third;
    expect(latest.categories.single.name, 'new');
    expect(repository.isLatest('t1', latest), isTrue);
  });
}

"""顾客端 Flutter Web 托管验收（ADR-0004 D2/D3/D5，联调清单 E2）。

覆盖：/t/{code} 托管与 SPA fallback、根级资产路由、构建缺失引导页（A1）、
路径穿越防护、旧顾客 H5 已删除（A 组联调用例的自动化部分）。
"""
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from somnia import db
from somnia.main import FLUTTER_DIR, app
from somnia.seed import seed


@pytest.fixture
def client():
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    db._conn.executescript(db.SCHEMA)
    seed()
    with TestClient(app) as c:
        yield c
    db._conn.close()
    db._conn = previous


def _build_present() -> bool:
    return (FLUTTER_DIR / "index.html").is_file()


def test_customer_entry_serves_flutter_or_guide(client):
    """有构建 → 返回 Flutter index；无构建 → 503 引导页（不白屏）。"""
    response = client.get('/t/t-a1b2c3')
    assert response.status_code == (200 if _build_present() else 503), response.text
    assert 'text/html' in response.headers['content-type']
    if _build_present():
        # Flutter 构建入口的特征：加载器脚本 + 根级 base href（D3）
        assert 'flutter_bootstrap.js' in response.text or 'main.dart.js' in response.text
        assert '<base href="/">' in response.text
    else:
        assert '尚未构建' in response.text and 'sync_flutter_web' in response.text


def test_spa_fallback_for_deep_links(client):
    """/t/{code}/… 子路径统一回落应用入口，刷新可恢复（A3）。"""
    for path in ('/t/t-a1b2c3/dish/d3001', '/t/t-a1b2c3/order/o1', '/t/t-a1b2c3/confirm'):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        assert 'text/html' in response.headers['content-type']


@pytest.mark.skipif(not _build_present(), reason="未同步 Flutter 构建产物（scripts/sync_flutter_web.py）")
def test_root_level_assets_same_origin(client):
    """根级资产路由：main.dart.js / flutter_bootstrap.js / assets / canvaskit / images（A4）。"""
    checks = [
        '/main.dart.js', '/flutter_bootstrap.js', '/flutter.js', '/version.json',
        '/assets/FontManifest.json',
        '/canvaskit/canvaskit.js', '/images/menu/beef1.jpg', '/favicon.png',
    ]
    for path in checks:
        response = client.get(path)
        assert response.status_code == 200, (path, response.status_code)


@pytest.mark.skipif(not _build_present(), reason="未同步 Flutter 构建产物")
def test_missing_asset_returns_404(client):
    assert client.get('/assets/no-such-file.bin').status_code == 404
    assert client.get('/images/menu/no-such.jpg').status_code == 404


def test_no_build_guide_page(client, monkeypatch, tmp_path):
    """构建缺失时 /t/* 返回引导页并列出构建与同步步骤（A1）。"""
    monkeypatch.setattr('somnia.main.FLUTTER_DIR', tmp_path / 'not-built')
    for path in ('/t/t-a1b2c3', '/t/t-a1b2c3/dish/d3001'):
        response = client.get(path)
        assert response.status_code == 503
        body = response.text
        assert 'flutter build web' in body and 'sync_flutter_web' in body
        assert '顾客端页面尚未构建' in body


def test_old_customer_h5_removed(client):
    """旧 H5 顾客页已删除（D5）：无残留入口。"""
    assert client.get('/static/customer/index.html').status_code == 404
    assert client.get('/static/customer/app.js').status_code == 404


def test_public_table_qr_overview_removed(client):
    response = client.get('/')
    assert response.status_code == (200 if _build_present() else 503)
    assert 't-a1b2c3' not in response.text


def test_path_traversal_blocked(client):
    """资产路由不得逃出构建目录。"""
    for path in ('/assets/../somnia/db.py', '/images/../../data/config.json'):
        response = client.get(path)
        assert response.status_code in (404,), (path, response.status_code)


def test_merchant_console_and_sw_untouched(client):
    """顾客端切换不影响商家工作台与根级 SW。"""
    response = client.get('/m/')
    assert response.status_code == 200 and 'text/html' in response.headers['content-type']
    sw = client.get('/sw.js')
    assert sw.status_code == 200
    # 版本号随每次静态资源变更递增，这里校验服务内容与仓库内 sw.js 一致。
    assert sw.text.splitlines() == (Path(__file__).resolve().parents[1] / 'static' / 'sw.js').read_text(encoding='utf-8').splitlines()
    assert '/static/customer/' not in sw.text

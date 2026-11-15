"""007 变更：商家订单列表与角标默认仅显示近两天（门店本地时间昨天 00:00 起）的订单。

覆盖跨日边界（昨天 23:59 显示、前天 00:01 不显示）、显式 date 单日查询不变、
分页在过滤后的结果集上正常、旧订单详情接口不受影响。
"""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from somnia import db
from somnia.main import app
from somnia.seed import seed
from somnia.utils import TZ, local_now, short_id

STORE_ID = "s01"


@pytest.fixture
def env(monkeypatch):
    previous = db._conn
    db._conn = sqlite3.connect(':memory:', check_same_thread=False)
    db._conn.row_factory = sqlite3.Row
    from somnia import payment_listener_inbox
    from somnia.routers import payment_listener
    db._conn.executescript(db.SCHEMA + payment_listener_inbox.SCHEMA + payment_listener.SCHEMA)
    seed()
    with TestClient(app) as client:
        token = client.post('/api/v1/auth/merchant/login',
                            json={'username': 'manager', 'password': 'manager123'}).json()['data']['accessToken']
        yield client, {'Authorization': 'Bearer ' + token}
    db._conn.close()
    db._conn = previous


def local_utc(days_ago: int, hour: int, minute: int) -> str:
    """N 天前本地时间的 UTC ISO 表示，用于构造跨日边界订单。"""
    moment = local_now() - timedelta(days=days_ago)
    point = datetime(moment.year, moment.month, moment.day, hour, minute, tzinfo=TZ)
    return point.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def insert_order(no: str, status: str, created_at: str, store_id: str = STORE_ID) -> str:
    order_id = short_id('o', 10)
    db.execute(
        "INSERT INTO orders (id,no,store_id,table_id,table_session_id,status,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (order_id, no, store_id, 't-1', 'ts-' + no, status, created_at, created_at),
    )
    return order_id


def list_nos(client, headers, **params):
    data = client.get('/api/v1/merchant/orders', headers=headers, params=params).json()['data']
    return data, [row['no'] for row in data['list']]


def test_cross_day_boundary_orders(env):
    """昨天 23:59 创建的订单显示，前天 00:01 创建的不出现在任何页签。"""
    client, headers = env
    insert_order('R-Y2359', 'pending_accept', local_utc(1, 23, 59))
    insert_order('R-Y0000', 'completed', local_utc(1, 0, 0))      # 起点（昨天 00:00）应包含
    insert_order('R-OLD-P', 'pending_accept', local_utc(2, 0, 1))
    insert_order('R-OLD-C', 'completed', local_utc(2, 0, 1))
    insert_order('R-TODAY', 'cooking', local_utc(0, 0, 1))

    data, nos = list_nos(client, headers)
    assert data['total'] == 3 and set(nos) == {'R-Y2359', 'R-Y0000', 'R-TODAY'}
    # 每个状态页签都看不到前天的订单
    for status in ('pending_accept', 'cooking', 'completed', 'cancelled', 'pending_all'):
        _, tab_nos = list_nos(client, headers, status=status)
        assert 'R-OLD-P' not in tab_nos and 'R-OLD-C' not in tab_nos, status

    summary = client.get('/api/v1/merchant/orders/summary', headers=headers).json()['data']
    assert summary['pending_accept'] == 1 and summary['cooking'] == 1 and summary['completed'] == 1
    assert summary['pendingTotal'] == 1


def test_explicit_date_query_keeps_single_day_behavior(env):
    """显式 date 的单日查询行为与变更前一致，可查到超出近两天窗口的历史订单。"""
    client, headers = env
    insert_order('R-OLD-P', 'pending_accept', local_utc(2, 0, 1))
    recent_day = (local_now() - timedelta(days=1)).strftime('%Y-%m-%d')
    older_day = (local_now() - timedelta(days=2)).strftime('%Y-%m-%d')

    data, nos = list_nos(client, headers, date=older_day)
    assert data['total'] == 1 and nos == ['R-OLD-P']
    data, nos = list_nos(client, headers, date=recent_day)
    assert data['total'] == 0


def test_invalid_date_is_rejected(env):
    client, headers = env
    response = client.get('/api/v1/merchant/orders', headers=headers, params={'date': '2026/11/01'})
    assert response.status_code == 400 and response.json()['code'] == 4000


def test_pagination_on_filtered_window(env):
    """分页与加载更多在过滤后的结果集上无漏页、重复或把旧订单翻出来。"""
    client, headers = env
    for index in range(3):
        insert_order('R-P%d' % index, 'pending_accept', local_utc(1, 12, index))
    insert_order('R-OLD-P', 'pending_accept', local_utc(3, 12, 0))

    page1, nos1 = list_nos(client, headers, status='pending_accept', page=1, pageSize=2)
    page2, nos2 = list_nos(client, headers, status='pending_accept', page=2, pageSize=2)
    assert page1['total'] == 3 and len(nos1) == 2
    assert page2['total'] == 3 and len(nos2) == 1
    assert not set(nos1) & set(nos2) and 'R-OLD-P' not in nos1 + nos2
    # 超出末页：空页而不是重复数据
    page3, nos3 = list_nos(client, headers, status='pending_accept', page=3, pageSize=2)
    assert page3['total'] == 3 and nos3 == []


def test_old_order_detail_and_events_unaffected(env):
    """旧订单详情链接仍可打开；事件轮询接口不施加时间过滤。

    F-M014 起 firstPoll 由显式 first=1 触发：游标为 0 的普通轮询必须真实返回
    id>0 的事件，否则登录后产生的第一个事件（如 checkout.paid）会被静默跳过。"""
    client, headers = env
    old_id = insert_order('R-OLD-P', 'completed', local_utc(5, 10, 0))
    detail = client.get('/api/v1/merchant/orders/' + old_id, headers=headers)
    assert detail.status_code == 200 and detail.json()['data']['no'] == 'R-OLD-P'

    # 显式首次轮询：跳过历史，只回当前游标
    events = client.get('/api/v1/merchant/orders/events', headers=headers, params={'since': 0, 'first': '1'})
    data = events.json()['data']
    assert events.status_code == 200 and data['firstPoll'] is True
    boot_cursor = data['cursor']

    # 游标为 0 的普通轮询：真实返回已存在的事件（不因 since=0 被当作首次进入）
    db.execute("INSERT INTO events (store_id,type,order_id,payload_json,created_at) VALUES (?,?,?,?,?)",
               (STORE_ID, 'order.created', old_id, '{}', local_utc(5, 10, 0)))
    events = client.get('/api/v1/merchant/orders/events', headers=headers, params={'since': 0})
    data = events.json()['data']
    assert events.status_code == 200 and data['firstPoll'] is False
    assert [event['type'] for event in data['events']] == ['order.created']
    assert data['cursor'] > boot_cursor

    # 游标之后的普通轮询为空；首次轮询始终跳过历史
    events = client.get('/api/v1/merchant/orders/events', headers=headers, params={'since': data['cursor']})
    assert events.json()['data']['events'] == []
    events = client.get('/api/v1/merchant/orders/events', headers=headers, params={'since': 0, 'first': '1'})
    assert events.json()['data']['firstPoll'] is True and events.json()['data']['events'] == []


def test_tester_store_isolation_with_same_window(env):
    """测试门店与正式门店同窗口口径，且数据互相隔离。"""
    client, headers = env
    insert_order('R-M-RECENT', 'pending_accept', local_utc(1, 23, 59))
    insert_order('R-M-OLD', 'pending_accept', local_utc(2, 0, 1))
    insert_order('R-T-RECENT', 'pending_accept', local_utc(1, 23, 59), store_id='somnia_isolated_test_store')
    insert_order('R-T-OLD', 'completed', local_utc(2, 0, 1), store_id='somnia_isolated_test_store')

    token = client.post('/api/v1/auth/merchant/login',
                        json={'username': 'test', 'password': 'test123?'}).json()['data']['accessToken']
    tester = {'Authorization': 'Bearer ' + token}

    _, manager_nos = list_nos(client, headers, status='pending_accept')
    assert manager_nos == ['R-M-RECENT']
    _, tester_nos = list_nos(client, tester, status='pending_accept')
    assert tester_nos == ['R-T-RECENT']

    manager_summary = client.get('/api/v1/merchant/orders/summary', headers=headers).json()['data']
    tester_summary = client.get('/api/v1/merchant/orders/summary', headers=tester).json()['data']
    assert manager_summary['pending_accept'] == 1 and tester_summary['pending_accept'] == 1
    assert manager_summary['completed'] == 0 and tester_summary['completed'] == 0


def test_pending_snapshot_complete_filtered_and_isolated(env):
    client, manager = env
    expected = {insert_order('SNAP-%03d' % i, 'pending_accept', local_utc(1, 12, 0)) for i in range(105)}
    insert_order('SNAP-OLD', 'pending_accept', local_utc(3, 12, 0))
    insert_order('SNAP-PAY', 'pending_pay', local_utc(1, 12, 0))
    foreign = insert_order('SNAP-OTHER', 'pending_accept', local_utc(1, 12, 0), store_id='somnia_isolated_test_store')
    assert client.get('/api/v1/merchant/orders/pending-snapshot').status_code == 401
    snapshot = client.get('/api/v1/merchant/orders/pending-snapshot', headers=manager)
    assert snapshot.status_code == 200
    assert set(snapshot.json()['data']['orderIds']) == expected
    token = client.post('/api/v1/auth/merchant/login', json={'username': 'test', 'password': 'test123?'}).json()['data']['accessToken']
    tester = {'Authorization': 'Bearer ' + token}
    assert client.get('/api/v1/merchant/orders/pending-snapshot', headers=tester).json()['data']['orderIds'] == [foreign]
    departing = next(iter(expected))
    db.execute("UPDATE orders SET status='cooking' WHERE id=?", (departing,))
    arriving = insert_order('SNAP-REPLACEMENT', 'pending_accept', local_utc(1, 12, 0))
    new_snapshot = client.get('/api/v1/merchant/orders/pending-snapshot', headers=manager).json()['data']['orderIds']
    assert set(new_snapshot) == expected - {departing} | {arriving}

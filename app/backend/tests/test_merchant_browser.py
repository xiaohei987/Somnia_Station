"""Browser integration against a disposable running backend.

Run with SOMNIA_TEST_URL and optionally SOMNIA_TEST_BROWSER (installed Edge/Chromium).
Never run against a production database: this test creates merchant sessions.
"""
import asyncio
import os
from playwright.async_api import async_playwright

BASE = os.environ.get('SOMNIA_TEST_URL', 'http://127.0.0.1:18765')
BROWSER = os.environ.get('SOMNIA_TEST_BROWSER')
KEY = 'somnia:merchant:session'

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, **({'executable_path': BROWSER} if BROWSER else {}))
        context = await browser.new_context(service_workers='block')
        if os.environ.get('SOMNIA_TEST_DISABLE_WEB_LOCKS') == '1':
            await context.add_init_script("Object.defineProperty(navigator, 'locks', {value: undefined})")
        a = await context.new_page()
        await a.goto(BASE + '/m/')
        await a.locator('#username').fill('manager')
        await a.locator('#password').fill('manager123')
        await a.locator('#doLogin').click()
        await a.locator('#logoutBtn').wait_for()
        b = await context.new_page()
        await b.goto(BASE + '/m/')
        await b.locator('#logoutBtn').wait_for()
        refreshes = []
        async def slow_refresh(route):
            refreshes.append(1)
            await asyncio.sleep(.5)
            await route.continue_()
        await context.route('**/auth/merchant/refresh', slow_refresh)
        await a.evaluate("key => {let s=JSON.parse(localStorage.getItem(key)); s.refreshAt=1; localStorage.setItem(key,JSON.stringify(s));}", KEY)
        await asyncio.gather(a.reload(), b.reload())
        try:
            await asyncio.gather(a.locator('#logoutBtn').wait_for(timeout=10000), b.locator('#logoutBtn').wait_for(timeout=10000))
        except Exception:
            print('TAB A:', await a.locator('body').inner_text())
            print('TAB B:', await b.locator('body').inner_text())
            raise
        assert len(refreshes) == 1, 'same-origin tabs must share one renewal'
        await context.unroute('**/auth/merchant/refresh', slow_refresh)
        # Simulate WebView being killed after the server reply was journaled but
        # before localStorage's batched write reached disk.
        before = await a.evaluate('key => localStorage.getItem(key)', KEY)
        await a.evaluate("key => {let s=JSON.parse(localStorage.getItem(key)); s.refreshAt=1; localStorage.setItem(key,JSON.stringify(s));}", KEY)
        await a.reload(); await a.locator('#logoutBtn').wait_for()
        rotated = await a.evaluate('key => JSON.parse(localStorage.getItem(key)).refreshToken', KEY)
        await a.evaluate('([key,value]) => localStorage.setItem(key,value)', [KEY, before])
        await a.reload(); await a.locator('#logoutBtn').wait_for()
        assert await a.evaluate('key => JSON.parse(localStorage.getItem(key)).refreshToken', KEY) == rotated
        # A write which receives an explicit access-expired response must not be replayed.
        order = {'orderId': 'renewal-test', 'status': 'pending_accept', 'table': {'name': '测试桌'},
                 'diners': 1, 'items': [], 'amount': {'total': 0, 'itemCount': 0}}
        write_calls = []
        async def order_list(route):
            await route.fulfill(json={'code': 0, 'data': {'list': [order], 'total': 1}})
        async def order_action(route):
            write_calls.append(1)
            await route.fulfill(status=401, json={'code': 4010, 'message': 'expired', 'data': {'reason': 'access_expired'}})
        async def order_detail(route):
            await route.fulfill(json={'code': 0, 'data': order})
        await context.route('**/merchant/orders?*', order_list)
        await context.route('**/merchant/orders/renewal-test/accept', order_action)
        await context.route('**/merchant/orders/renewal-test', order_detail)
        await a.reload(); await a.locator('[data-act=accept]').wait_for()
        a.on('dialog', lambda dialog: dialog.accept())
        await a.locator('[data-act=accept]').click()
        await a.get_by_text('操作结果待确认，订单当前状态：待接单').wait_for()
        assert len(write_calls) == 1, 'expired write must not be replayed'
        await context.unroute('**/merchant/orders?*', order_list)
        await context.unroute('**/merchant/orders/renewal-test/accept', order_action)
        await context.unroute('**/merchant/orders/renewal-test', order_detail)
        # The server commits a rotation but the response is dropped. Retry must recover it.
        attempts = []
        async def lost_response(route):
            attempts.append(1)
            if len(attempts) == 1:
                await route.fetch()
                await route.abort()
            else:
                await route.continue_()
        await context.route('**/auth/merchant/refresh', lost_response)
        await a.evaluate("key => {let s=JSON.parse(localStorage.getItem(key)); s.refreshAt=1; localStorage.setItem(key,JSON.stringify(s));}", KEY)
        await a.reload()
        await a.locator('#retryBoot').wait_for()
        assert await a.evaluate('key => !!localStorage.getItem(key)', KEY)
        await a.locator('#retryBoot').click()
        await a.locator('#logoutBtn').wait_for()
        assert len(attempts) == 2, 'lost rotation response must be retried'
        await context.unroute('**/auth/merchant/refresh', lost_response)
        # Temporary server failures preserve credentials and offer recovery.
        async def unavailable(route):
            await route.fulfill(status=503, content_type='application/json', body='{"code":5000,"message":"暂不可用"}')
        await context.route('**/auth/merchant/refresh', unavailable)
        await a.evaluate("key => {let s=JSON.parse(localStorage.getItem(key)); s.refreshAt=1; localStorage.setItem(key,JSON.stringify(s));}", KEY)
        await a.reload(); await a.locator('#retryBoot').wait_for()
        assert await a.evaluate('key => !!localStorage.getItem(key)', KEY)
        await context.unroute('**/auth/merchant/refresh', unavailable)
        await a.locator('#retryBoot').click(); await a.locator('#logoutBtn').wait_for()
        # A request that never receives headers is aborted by the client timeout.
        release_timeout = asyncio.Event()
        async def timeout_refresh(route):
            await release_timeout.wait()
            try:
                await route.abort()
            except Exception:
                pass
        await context.route('**/auth/merchant/refresh', timeout_refresh)
        await a.evaluate("key => {let s=JSON.parse(localStorage.getItem(key)); s.refreshAt=1; localStorage.setItem(key,JSON.stringify(s));}", KEY)
        await a.reload(); await a.locator('#retryBoot').wait_for(timeout=22000)
        assert await a.evaluate('key => !!localStorage.getItem(key)', KEY)
        await context.unroute('**/auth/merchant/refresh', timeout_refresh)
        release_timeout.set()
        await a.locator('#retryBoot').click(); await a.locator('#logoutBtn').wait_for()
        # Offline logout clears local credentials and reports the unknown server state.
        await context.set_offline(True)
        await a.locator('#logoutBtn').click()
        await a.get_by_text('已退出本机；无法确认服务端会话是否撤销').wait_for()
        assert not await a.evaluate('key => localStorage.getItem(key)', KEY)
        await b.get_by_text('本机登录已退出').wait_for()
        await a.wait_for_function("""() => new Promise((resolve, reject) => {
          let request=indexedDB.open('somnia-auth-state',1);
          request.onerror=reject; request.onsuccess=() => {
            let db=request.result, tx=db.transaction('records'), get=tx.objectStore('records').get('refresh');
            get.onsuccess=() => resolve(!get.result); get.onerror=reject;
          };
        })""")
        await context.set_offline(False)
        # A refresh reply arriving after logout must never resurrect credentials.
        await a.locator('#username').fill('manager'); await a.locator('#password').fill('manager123')
        await a.locator('#doLogin').click(); await a.locator('#logoutBtn').wait_for()
        await b.reload(); await b.locator('#logoutBtn').wait_for()
        committed, release = asyncio.Event(), asyncio.Event()
        async def hold_refresh(route):
            response = await route.fetch()
            committed.set()
            await release.wait()
            await route.fulfill(response=response)
        await context.route('**/auth/merchant/refresh', hold_refresh)
        await a.evaluate("key => {let s=JSON.parse(localStorage.getItem(key)); s.refreshAt=1; localStorage.setItem(key,JSON.stringify(s));}", KEY)
        reload_a = asyncio.create_task(a.reload())
        await asyncio.wait_for(committed.wait(), timeout=10)
        await b.locator('#logoutBtn').click()
        await b.get_by_text('已退出，当前设备会话已撤销').wait_for()
        release.set()
        await reload_a
        await a.locator('#doLogin').wait_for()
        assert not await a.evaluate('key => localStorage.getItem(key)', KEY)
        await context.unroute('**/auth/merchant/refresh', hold_refresh)
        # An old account's in-flight store refresh must not overwrite the new
        # account's store after logout and tester login.
        await a.locator('#username').fill('manager'); await a.locator('#password').fill('manager123')
        await a.locator('#doLogin').click(); await a.locator('#logoutBtn').wait_for()
        old_store_ready, release_store = asyncio.Event(), asyncio.Event()
        held = []
        async def hold_old_store(route):
            if not held and route.request.method == 'GET':
                held.append(1)
                response = await route.fetch()
                old_store_ready.set()
                await release_store.wait()
                await route.fulfill(response=response)
            else:
                await route.continue_()
        await context.route('**/api/v1/merchant/store', hold_old_store)
        await a.locator('[data-view=settings]').click()
        await asyncio.wait_for(old_store_ready.wait(), timeout=10)
        logout_ready, release_logout = asyncio.Event(), asyncio.Event()
        async def hold_logout(route):
            response = await route.fetch()
            logout_ready.set()
            await release_logout.wait()
            await route.fulfill(response=response)
        await context.route('**/api/v1/auth/merchant/logout-session', hold_logout)
        await a.locator('#logoutBtn').click()
        await asyncio.wait_for(logout_ready.wait(), timeout=10)
        await a.locator('#username').fill('test'); await a.locator('#password').fill('test123?')
        release_logout.set()
        await asyncio.sleep(.3)
        assert await a.locator('#username').input_value() == 'test'
        assert await a.locator('#password').input_value() == 'test123?'
        await context.unroute('**/api/v1/auth/merchant/logout-session', hold_logout)
        await a.locator('#doLogin').click(); await a.locator('[data-view=test]').wait_for()
        await a.locator('[data-view=settings]').click()
        await a.wait_for_function("document.querySelector('#storeName')?.value === '测试门店'")
        release_store.set()
        await asyncio.sleep(.4)
        await a.locator('[data-view=orders]').click()
        assert await a.locator('.topbar h1').inner_text() == '测试门店', 'old account store leaked after account switch'
        await context.unroute('**/api/v1/merchant/store', hold_old_store)
        await browser.close()
        print('PASS: parallel renewal, crash recovery, safe writes, offline and concurrent logout')

if __name__ == '__main__':
    asyncio.run(main())

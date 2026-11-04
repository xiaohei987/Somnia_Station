import logging, sqlite3, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from somnia import config, db, security
from somnia.seed import seed
from somnia.errors import ApiError

class MerchantSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        path = Path(cls.directory.name)
        cls.settings = patch.multiple(config, DATA_DIR=path, DB_PATH=path / 'somnia.db',
                                      SECRET_FILE=path / 'secret.key', UPLOAD_DIR=path / 'uploads', LOG_DIR=path / 'logs')
        cls.settings.start()
        cls.old_connection, db._conn = db._conn, None
        db.connect(); seed()
        cls.staff = db.query_one('SELECT * FROM staff WHERE username=?', ('manager',))
    @classmethod
    def tearDownClass(cls):
        db._conn.close()
        db._conn = cls.old_connection
        cls.settings.stop()
        cls.directory.cleanup()
    def test_rotation_expiry_and_revoke(self):
        with patch.object(config, 'MERCHANT_TOKEN_TTL_HOURS', 2), patch('somnia.security.time.time', return_value=1000000):
            first = security.create_merchant_session(self.staff)
            payload = security.decode_merchant_token(first['accessToken'])
            self.assertEqual(first['expiresIn'], 7200)
            self.assertEqual(payload['exp'] - payload['iat'], 7200)
            second = security.refresh_merchant_session(first['refreshToken'], 'one')
            self.assertEqual(second['refreshToken'], security.refresh_merchant_session(first['refreshToken'], 'one')['refreshToken'])
            with self.assertRaises(ApiError): security.refresh_merchant_session(first['refreshToken'], 'other')
            db.execute('UPDATE merchant_sessions SET revoked=1 WHERE id=?', (payload['sid'],))
            with self.assertRaises(ApiError): security.refresh_merchant_session(second['refreshToken'], 'two')
            with self.assertRaises(ApiError): security.validate_merchant_session(payload)
    def test_expiry_and_legacy(self):
        with patch('somnia.security.time.time', return_value=1000000):
            for field in ('idle_expires', 'absolute_expires'):
                first = security.create_merchant_session(self.staff)
                sid = security.decode_merchant_token(first['accessToken'])['sid']
                db.execute('UPDATE merchant_sessions SET ' + field + '=? WHERE id=?', (1000000, sid))
                with self.assertRaises(ApiError): security.refresh_merchant_session(first['refreshToken'], 'one')
            security.validate_merchant_session(security.decode_merchant_token(security.issue_merchant_token(self.staff)))
    def test_http_contract_and_independent_sessions(self):
        from fastapi.testclient import TestClient
        from somnia.main import app
        client = TestClient(app)
        def login():
            response = client.post('/api/v1/auth/merchant/login', json={'username':'manager', 'password':'manager123'})
            self.assertEqual(response.status_code, 200)
            return response.json()['data']
        first, other = login(), login()
        headers = {'Authorization': 'Bearer ' + first['accessToken']}
        result = client.post('/api/v1/auth/merchant/refresh', json={'refreshToken':first['refreshToken'], 'requestId':'a'*32})
        self.assertEqual(result.status_code, 200)
        retry = client.post('/api/v1/auth/merchant/refresh', json={'refreshToken':first['refreshToken'], 'requestId':'a'*32})
        self.assertEqual(result.json()['data']['refreshToken'], retry.json()['data']['refreshToken'])
        self.assertTrue(client.post('/api/v1/auth/merchant/logout', headers=headers).json()['data']['serverRevoked'])
        self.assertEqual(client.get('/api/v1/auth/merchant/me', headers=headers).json()['data']['reason'], 'session_revoked')
        self.assertEqual(client.get('/api/v1/auth/merchant/me', headers={'Authorization':'Bearer '+other['accessToken']}).status_code, 200)
        pending = login()
        body = {'refreshToken': pending['refreshToken'], 'requestId': 'b' * 32}
        rotated = client.post('/api/v1/auth/merchant/refresh', json=body).json()['data']
        self.assertFalse(client.post('/api/v1/auth/merchant/logout-session', json={**body, 'requestId': 'c' * 32}).json()['data']['serverRevoked'])
        self.assertTrue(client.post('/api/v1/auth/merchant/logout-session', json=body).json()['data']['serverRevoked'])
        self.assertEqual(client.post('/api/v1/auth/merchant/refresh', json={'refreshToken': rotated['refreshToken'], 'requestId': 'd' * 32}).json()['data']['reason'], 'session_revoked')

    def test_disabled(self):
        creds = security.create_merchant_session(self.staff)
        db.execute('UPDATE staff SET active=0 WHERE id=?', (self.staff['id'],))
        try:
            with self.assertRaises(ApiError) as error: security.refresh_merchant_session(creds['refreshToken'], 'one')
            self.assertEqual(error.exception.data['reason'], 'account_disabled')
        finally: db.execute('UPDATE staff SET active=1 WHERE id=?', (self.staff['id'],))

    def test_access_expiry_sliding_and_absolute_limit(self):
        with patch.object(config, 'MERCHANT_TOKEN_TTL_HOURS', 2), patch.object(config, 'MERCHANT_SESSION_IDLE_DAYS', 1), patch.object(config, 'MERCHANT_SESSION_ABSOLUTE_DAYS', 2):
            with patch('somnia.security.time.time', return_value=1000000):
                first = security.create_merchant_session(self.staff)
            with patch('somnia.security.time.time', return_value=1000000 + 7200):
                with self.assertRaises(ApiError) as error:
                    security.decode_merchant_token(first['accessToken'])
                self.assertEqual(error.exception.data['reason'], 'access_expired')
                second = security.refresh_merchant_session(first['refreshToken'], 'request-one')
                self.assertEqual(second['idleExpiresAt'], 1000000 + 7200 + 86400)
            with patch('somnia.security.time.time', return_value=1000000 + 86400 + 3600):
                third = security.refresh_merchant_session(second['refreshToken'], 'request-two')
                self.assertEqual(third['idleExpiresAt'], first['absoluteExpiresAt'])
            with patch('somnia.security.time.time', return_value=first['absoluteExpiresAt']):
                with self.assertRaises(ApiError) as error:
                    security.refresh_merchant_session(third['refreshToken'], 'request-three')
                self.assertEqual(error.exception.data['reason'], 'session_expired')

    def test_concurrent_replay_and_reopen(self):
        first = security.create_merchant_session(self.staff)
        def rotate(_):
            return security.refresh_merchant_session(first['refreshToken'], 'same-request-id')
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(rotate, range(4)))
        self.assertEqual(len({result['refreshToken'] for result in results}), 1)
        db._conn.close(); db._conn = None
        db.connect()
        payload = security.decode_merchant_token(results[0]['accessToken'])
        security.validate_merchant_session(payload)
        self.assertTrue(security.refresh_merchant_session(results[0]['refreshToken'], 'new-request-id')['accessToken'])

    def test_access_log_removes_query(self):
        from somnia.main import _AccessLogWithoutQuery
        record = logging.LogRecord('uvicorn.access', logging.INFO, '', 1, '%s - "%s %s HTTP/%s" %d',
                                   ('client', 'GET', '/legacy?token=secret', '1.1', 200), None)
        _AccessLogWithoutQuery().filter(record)
        self.assertNotIn('secret', record.getMessage())

    def test_upgrade_preserves_existing_data(self):
        legacy_path = Path(self.directory.name) / 'legacy.db'
        conn = sqlite3.connect(str(legacy_path))
        conn.execute('CREATE TABLE preserved (value TEXT NOT NULL)')
        conn.execute('INSERT INTO preserved VALUES (?)', ('existing data',))
        conn.execute('CREATE TABLE merchant_sessions (id TEXT PRIMARY KEY, staff_id TEXT NOT NULL, refresh_hash TEXT NOT NULL UNIQUE, idle_expires INTEGER NOT NULL, absolute_expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)')
        conn.commit(); conn.close()
        original, db._conn = db._conn, None
        try:
            with patch.object(config, 'DB_PATH', legacy_path):
                migrated = db.connect()
                self.assertEqual(migrated.execute('SELECT value FROM preserved').fetchone()[0], 'existing data')
                columns = {row[1] for row in migrated.execute('PRAGMA table_info(merchant_sessions)')}
                self.assertTrue({'previous_hash', 'request_id'}.issubset(columns))
                migrated.close()
        finally:
            db._conn = original

if __name__ == '__main__': unittest.main()

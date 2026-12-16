"""F-M015 官方更新服务测试：渠道选择、清单校验、缓存与安全边界。"""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from somnia import config, update_service
from somnia.errors import ApiError, E_NOT_FOUND, E_PARAM, E_UPSTREAM

REPO = "xiaoheiyaya/somnia_-station"
RELEASE_LIST_URL = "https://gitee.com/api/v5/repos/%s/releases?per_page=20" % REPO


def manifest(version_code=7, version_name="1.3.0", min_version_code=6, channel="stable", **overrides):
    value = {
        "versionCode": version_code,
        "versionName": version_name,
        "minVersionCode": min_version_code,
        "channel": channel,
        "apkUrl": "https://gitee.com/%s/releases/download/v%s/SomniaStation-%s.apk"
        % (REPO, version_name, version_name),
        "sha256": "a" * 64,
        "size": 56000,
        "notes": "修复若干问题",
        "publishedAt": "2026-12-11T12:00:00+08:00",
    }
    value.update(overrides)
    return value


def release(tag="v1.3.0", prerelease=False, assets=None, **overrides):
    value = {
        "tag_name": tag,
        "prerelease": prerelease,
        "assets": [{"name": name} for name in (assets or ["update.json", "SomniaStation-1.3.0.apk"])],
    }
    value.update(overrides)
    return value


class UpdateServiceTests(unittest.TestCase):
    def setUp(self):
        update_service.reset_cache()
        self.patches = [
            patch.object(config, "APP_UPDATE_REPO", REPO),
            patch.object(config, "APP_UPDATE_CACHE_TTL_SECONDS", 300),
            patch.object(config, "APP_UPDATE_STALE_SECONDS", 86400),
            patch.object(config, "APP_UPDATE_ENABLED", True),
            patch.object(update_service.socket, "getaddrinfo",
                         return_value=[(None, None, None, "", ("140.82.112.3", 443))]),
        ]
        for item in self.patches:
            item.start()
        self.calls = []

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        update_service.reset_cache()

    def serve(self, releases, manifests=None):
        """按 URL 返回 Release 列表与对应 update.json。"""
        manifests = manifests or {}

        def fake(url, max_bytes, allowed_hosts=None, max_redirects=None):
            self.calls.append(url)
            if url == RELEASE_LIST_URL:
                return json.dumps(releases, ensure_ascii=False).encode("utf-8")
            for tag, payload in manifests.items():
                if url.endswith("/%s/update.json" % tag):
                    if isinstance(payload, bytes):
                        return payload
                    return json.dumps(payload, ensure_ascii=False).encode("utf-8")
            raise AssertionError("unexpected URL: " + url)

        patcher = patch.object(update_service, "_http_get", side_effect=fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_stable_and_beta_select_their_own_prerelease(self):
        self.serve(
            [release(tag="v1.3.1-beta.1", prerelease=True, assets=["update.json", "SomniaStation-1.3.1-beta.1.apk"]),
             release(tag="v1.3.0", prerelease=False)],
            {
                "v1.3.0": manifest(),
                "v1.3.1-beta.1": manifest(version_code=8, version_name="1.3.1-beta.1",
                                         min_version_code=6, channel="beta"),
            },
        )
        stable = update_service.get_update("stable")
        self.assertEqual(stable["versionName"], "1.3.0")
        self.assertEqual(stable["channel"], "stable")
        beta = update_service.get_update("beta")
        self.assertEqual(beta["versionName"], "1.3.1-beta.1")
        self.assertEqual(beta["versionCode"], 8)

    def test_stable_selects_newest_release_regardless_of_list_order(self):
        self.serve(
            [
                release(tag="v1.3.0", prerelease=False, created_at="2026-12-10T10:00:00+08:00"),
                release(tag="v1.3.1", prerelease=False, created_at="2026-12-11T10:00:00+08:00",
                        assets=["update.json", "SomniaStation-1.3.1.apk"]),
            ],
            {
                "v1.3.0": manifest(),
                "v1.3.1": manifest(version_code=8, version_name="1.3.1", min_version_code=6),
            },
        )
        result = update_service.get_update("stable")
        self.assertEqual(result["versionCode"], 8)
        self.assertEqual(result["versionName"], "1.3.1")

    def test_beta_missing_returns_not_found_and_caches_it(self):
        self.serve([release()], {"v1.3.0": manifest()})
        with self.assertRaises(ApiError) as error:
            update_service.get_update("beta")
        self.assertEqual(error.exception.code, E_NOT_FOUND)
        calls = len(self.calls)
        with self.assertRaises(ApiError):
            update_service.get_update("beta")
        self.assertEqual(len(self.calls), calls, "无 beta 的结果也应在缓存期内复用")

    def test_source_archives_are_ignored_and_update_json_is_required(self):
        self.serve(
            [release(assets=["update.json", "SomniaStation-1.3.0.apk", "source.zip", "v1.3.0.tar.gz"])],
            {"v1.3.0": manifest()},
        )
        self.assertEqual(update_service.get_update("stable")["versionCode"], 7)
        update_service.reset_cache()
        self.serve([release(assets=["SomniaStation-1.3.0.apk"])])
        with self.assertRaises(ApiError) as error:
            update_service.get_update("stable")
        self.assertEqual(error.exception.code, E_UPSTREAM)

    def test_missing_apk_asset_is_rejected(self):
        self.serve([release(assets=["update.json"])], {"v1.3.0": manifest()})
        with self.assertRaises(ApiError) as error:
            update_service.get_update("stable")
        self.assertEqual(error.exception.code, E_UPSTREAM)

    def test_cache_hit_does_not_repeat_upstream_requests(self):
        self.serve([release()], {"v1.3.0": manifest()})
        first = update_service.get_update("stable")
        calls = len(self.calls)
        second = update_service.get_update("stable")
        self.assertEqual(first, second)
        self.assertEqual(len(self.calls), calls)
        self.assertEqual(calls, 2, "首次应请求 Release 列表和 update.json 各一次")

    def test_stale_cache_is_used_after_upstream_failure(self):
        clock = [1000.0]
        with patch.object(update_service, "_now", side_effect=lambda: clock[0]):
            self.serve([release()], {"v1.3.0": manifest()})
            first = update_service.get_update("stable")
            clock[0] += 301
            with patch.object(update_service, "_http_get", side_effect=OSError("offline")):
                self.assertEqual(update_service.get_update("stable"), first)
            clock[0] += 86401
            with patch.object(update_service, "_http_get", side_effect=OSError("offline")):
                with self.assertRaises(ApiError) as error:
                    update_service.get_update("stable")
                self.assertEqual(error.exception.code, E_UPSTREAM)
                self.assertEqual(error.exception.http_status, 503)

    def test_no_cache_upstream_failure_is_503(self):
        with patch.object(update_service, "_http_get", side_effect=OSError("offline")):
            with self.assertRaises(ApiError) as error:
                update_service.get_update("stable")
        self.assertEqual(error.exception.code, E_UPSTREAM)
        self.assertEqual(error.exception.http_status, 503)

    def test_malformed_upstream_json_is_rejected(self):
        self.serve([], {"v1.3.0": b"not-json"})
        with patch.object(update_service, "_http_get", return_value=b"not-json"):
            with self.assertRaises(ApiError) as error:
                update_service.get_update("stable")
        self.assertEqual(error.exception.code, E_UPSTREAM)

    def test_manifest_field_validation(self):
        cases = {
            "missing sha256": {"sha256": None},
            "uppercase sha256": {"sha256": "A" * 64},
            "zero size": {"size": 0},
            "too large size": {"size": 20 * 1024 * 1024 + 1},
            "non-int size": {"size": "56000"},
            "http apk": {"apkUrl": "http://gitee.com/%s/releases/download/v1.3.0/SomniaStation-1.3.0.apk" % REPO},
            "foreign host": {"apkUrl": "https://evil.example/SomniaStation-1.3.0.apk"},
            "not release path": {"apkUrl": "https://gitee.com/%s/archive/v1.3.0/SomniaStation-1.3.0.apk" % REPO},
            "channel mismatch": {"channel": "beta"},
            "min above version": {"minVersionCode": 8},
            "bad version name": {"versionName": "1.3.0 beta"},
            "notes too long": {"notes": "x" * 2001},
            "non-int version code": {"versionCode": "7"},
        }
        for label, overrides in cases.items():
            with self.subTest(label):
                update_service.reset_cache()
                self.serve([release()], {"v1.3.0": manifest(**overrides)})
                with self.assertRaises(ApiError) as error:
                    update_service.get_update("stable")
                self.assertEqual(error.exception.code, E_UPSTREAM)

    def test_tag_must_match_version_name(self):
        self.serve([release(tag="v1.3.0")], {"v1.3.0": manifest(version_name="1.3.1")})
        with self.assertRaises(ApiError) as error:
            update_service.get_update("stable")
        self.assertEqual(error.exception.code, E_UPSTREAM)

    def test_invalid_channel_and_disabled_service(self):
        with self.assertRaises(ApiError) as error:
            update_service.get_update("nightly")
        self.assertEqual(error.exception.code, E_PARAM)
        with patch.object(config, "APP_UPDATE_ENABLED", False):
            with self.assertRaises(ApiError) as error:
                update_service.get_update("stable")
            self.assertEqual(error.exception.code, E_NOT_FOUND)

    def test_redirects_are_validated_hop_by_hop(self):
        responses = [
            (302, {"location": "https://foruda.gitee.com/release/update.json"}, b""),
            (200, {}, b'{"ok": true}'),
        ]
        with patch.object(update_service, "_open_once", side_effect=responses):
            self.assertEqual(update_service._http_get(
                "https://gitee.com/x/y/releases/download/v1/update.json", 1024), b'{"ok": true}')

        with patch.object(update_service, "_open_once", return_value=(302, {"location": "http://gitee.com/x"}, b"")):
            with self.assertRaises(update_service.UpdateSecurityError):
                update_service._http_get("https://gitee.com/x/y", 1024)
        with patch.object(update_service, "_open_once", return_value=(302, {"location": "https://127.0.0.1/x"}, b"")):
            with self.assertRaises(update_service.UpdateSecurityError):
                update_service._http_get("https://gitee.com/x/y", 1024)
        with patch.object(update_service, "_open_once", return_value=(302, {"location": "https://evil.example/x"}, b"")):
            with self.assertRaises(update_service.UpdateSecurityError):
                update_service._http_get("https://gitee.com/x/y", 1024)

    def test_private_dns_address_is_rejected(self):
        info = [(None, None, None, "", ("10.0.0.8", 443))]
        with patch.object(update_service.socket, "getaddrinfo", return_value=info):
            with self.assertRaises(update_service.UpdateSecurityError):
                update_service._assert_public_addresses("gitee.com")

    def test_oversized_response_is_rejected(self):
        with patch.object(update_service, "_open_once", return_value=(200, {"content-length": "2048"}, b"x" * 17)):
            with self.assertRaises(update_service.UpdateServiceError):
                update_service._http_get("https://gitee.com/x/y", 16)

    def test_concurrent_requests_share_one_fetch(self):
        import time

        def slow(url, max_bytes, allowed_hosts=None, max_redirects=None):
            self.calls.append(url)
            time.sleep(0.05)
            if url == RELEASE_LIST_URL:
                return json.dumps([release()]).encode()
            return json.dumps(manifest()).encode()

        with patch.object(update_service, "_http_get", side_effect=slow):
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(lambda _: update_service.get_update("stable"), range(6)))
        self.assertTrue(all(result["versionCode"] == 7 for result in results))
        self.assertEqual(len(self.calls), 2)

    def test_http_route_contract(self):
        from fastapi.testclient import TestClient
        from somnia.main import app

        client = TestClient(app)
        with patch.object(update_service, "get_update", return_value=manifest()):
            response = client.get("/api/v1/app/update", params={"channel": "stable"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], 0)
        self.assertEqual(response.json()["data"]["versionCode"], 7)

        response = client.get("/api/v1/app/update", params={"channel": "nightly"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], E_PARAM)

        with patch.object(update_service, "get_update", side_effect=ApiError(E_NOT_FOUND, "暂无版本")):
            response = client.get("/api/v1/app/update", params={"channel": "beta"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], E_NOT_FOUND)

        with patch.object(update_service, "get_update", side_effect=ApiError(E_UPSTREAM, "更新服务暂时不可用")):
            response = client.get("/api/v1/app/update")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], E_UPSTREAM)


if __name__ == "__main__":
    unittest.main()

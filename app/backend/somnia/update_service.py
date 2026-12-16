"""官方商家 App 更新服务（F-M015）。

从 Gitee 公开 Release 读取 ``update.json``，校验后按渠道缓存并下发给 App。
安全边界：只访问 HTTPS 的 gitee.com 及其资产重定向主机 foruda.gitee.com，
逐跳校验重定向目标，拒绝环回、私有和保留地址；不保存、不记录任何 token。
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import re
import socket
import ssl
import threading
import time
import urllib.parse
from typing import Any, Dict, Iterable, Optional, Tuple

from . import config
from .errors import ApiError, E_NOT_FOUND, E_PARAM, E_UPSTREAM

logger = logging.getLogger("somnia.update")

CHANNELS = ("stable", "beta")
GITEE_HOST = "gitee.com"
ASSET_HOSTS = ("gitee.com", "foruda.gitee.com")
RELEASES_URL = "https://gitee.com/api/v5/repos/{repo}/releases?per_page=20"

CONNECT_TIMEOUT_SECONDS = 5
READ_TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 3
RELEASES_MAX_BYTES = 1024 * 1024
MANIFEST_MAX_BYTES = 64 * 1024
MAX_APK_BYTES = 20 * 1024 * 1024
MAX_NOTES_CHARS = 2000

_VERSION_NAME = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REPO = re.compile(r"^[0-9A-Za-z_.-]+/[0-9A-Za-z_.-]+$")


class UpdateServiceError(Exception):
    """上游响应不符合更新契约（不直接暴露给客户端）。"""


class UpdateSecurityError(UpdateServiceError):
    """URL、主机或地址类型不符合安全边界。"""


def _now() -> float:
    """便于测试替换的单调时钟。"""
    return time.monotonic()


def reset_cache() -> None:
    """清空进程内缓存；测试与运维应急使用。"""
    with _lock:
        _cache.clear()


_lock = threading.RLock()
_channel_locks = {channel: threading.Lock() for channel in CHANNELS}
_cache: Dict[str, Dict[str, Any]] = {}


def _repo() -> str:
    repo = (config.APP_UPDATE_REPO or "").strip()
    if not _REPO.match(repo):
        raise UpdateServiceError("更新仓库配置不合法")
    return repo


def _assert_public_addresses(host: str) -> None:
    """解析主机并拒绝任何非公网地址，防止 SSRF 与 DNS 重绑定。"""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as error:
        raise UpdateSecurityError("无法解析更新主机") from error
    if not infos:
        raise UpdateSecurityError("无法解析更新主机")
    for info in infos:
        address = str(info[4][0]).split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as error:
            raise UpdateSecurityError("更新主机地址不合法") from error
        if not ip.is_global:
            raise UpdateSecurityError("拒绝非公网更新地址")


def _validate_url(url: Any, allowed_hosts: Iterable[str]) -> str:
    if not isinstance(url, str) or not url or len(url) > 2048:
        raise UpdateSecurityError("更新 URL 不合法")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise UpdateSecurityError("更新 URL 必须使用 HTTPS")
    if parsed.username or parsed.password:
        raise UpdateSecurityError("更新 URL 不能包含凭据")
    if parsed.fragment:
        raise UpdateSecurityError("更新 URL 不能包含片段")
    host = (parsed.hostname or "").lower()
    if host not in set(allowed_hosts) or host not in ASSET_HOSTS:
        raise UpdateSecurityError("更新 URL 主机不在白名单")
    try:
        port = parsed.port
    except ValueError as error:
        raise UpdateSecurityError("更新 URL 端口不合法") from error
    if port not in (None, 443):
        raise UpdateSecurityError("更新 URL 端口不合法")
    if not parsed.path.startswith("/"):
        raise UpdateSecurityError("更新 URL 路径不合法")
    _assert_public_addresses(host)
    return url


def _open_once(url: str, max_bytes: int) -> Tuple[int, Dict[str, str], bytes]:
    """单跳 HTTPS GET；连接与读取使用不同超时，并限制响应体大小。"""
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    connection = http.client.HTTPSConnection(
        host, 443, timeout=CONNECT_TIMEOUT_SECONDS, context=ssl.create_default_context()
    )
    try:
        connection.connect()
        if connection.sock is not None:
            connection.sock.settimeout(READ_TIMEOUT_SECONDS)
        connection.request(
            "GET",
            path,
            headers={
                "User-Agent": "SomniaStationUpdater/1.0",
                "Accept": "application/json",
            },
        )
        response = connection.getresponse()
        headers = {key.lower(): value for key, value in response.getheaders()}
        length = headers.get("content-length")
        if length and length.isdigit() and int(length) > max_bytes:
            raise UpdateServiceError("上游响应超过大小限制")
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise UpdateServiceError("上游响应超过大小限制")
        return response.status, headers, body
    finally:
        connection.close()


def _http_get(
    url: str,
    max_bytes: int,
    allowed_hosts: Iterable[str] = ASSET_HOSTS,
    max_redirects: int = MAX_REDIRECTS,
) -> bytes:
    """手动跟随重定向，每一跳都校验 HTTPS 与主机白名单。"""
    current = url
    for _ in range(max_redirects + 1):
        _validate_url(current, allowed_hosts)
        status, headers, body = _open_once(current, max_bytes)
        if status in (301, 302, 303, 307, 308):
            location = headers.get("location")
            if not location:
                raise UpdateServiceError("上游重定向缺少 Location")
            current = urllib.parse.urljoin(current, location)
            continue
        if status != 200:
            raise UpdateServiceError("上游 HTTP 状态 %s" % status)
        if len(body) > max_bytes:
            raise UpdateServiceError("上游响应超过大小限制")
        return body
    raise UpdateServiceError("上游重定向次数过多")


def _decode_json(body: bytes, label: str) -> Any:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise UpdateServiceError("%s 不是 UTF-8" % label) from error
    try:
        return json.loads(text)
    except ValueError as error:
        raise UpdateServiceError("%s 不是合法 JSON" % label) from error


def _require_int(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise UpdateServiceError("%s 必须是整数" % field)
    if value < minimum or value > maximum:
        raise UpdateServiceError("%s 超出允许范围" % field)
    return value


def _require_text(value: Any, field: str, maximum: int, required: bool = True) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise UpdateServiceError("%s 必须是字符串" % field)
    if required and not value:
        raise UpdateServiceError("%s 不能为空" % field)
    if len(value) > maximum:
        raise UpdateServiceError("%s 超过长度限制" % field)
    return value


def _validate_manifest(
    manifest: Any, channel: str, prerelease: bool, asset_names: Iterable[str], repo: str
) -> Dict[str, Any]:
    if not isinstance(manifest, dict):
        raise UpdateServiceError("update.json 必须是对象")
    names = set(asset_names)
    version_code = _require_int(manifest.get("versionCode"), "versionCode", 1, 2000000000)
    version_name = _require_text(manifest.get("versionName"), "versionName", 64)
    if not _VERSION_NAME.match(version_name):
        raise UpdateServiceError("versionName 格式不合法")
    min_version_code = _require_int(manifest.get("minVersionCode"), "minVersionCode", 0, version_code)
    if min_version_code > version_code:
        raise UpdateServiceError("minVersionCode 不能大于 versionCode")
    declared_channel = manifest.get("channel")
    if declared_channel not in CHANNELS:
        raise UpdateServiceError("channel 不合法")
    if declared_channel != channel:
        raise UpdateServiceError("channel 与 prerelease 不一致")
    expected_prerelease = channel == "beta"
    if prerelease != expected_prerelease:
        raise UpdateServiceError("channel 与 prerelease 不一致")

    apk_name = "SomniaStation-%s.apk" % version_name
    if apk_name not in names:
        raise UpdateServiceError("Release 缺少 APK 资产")
    apk_url = _require_text(manifest.get("apkUrl"), "apkUrl", 2048)
    _validate_url(apk_url, (GITEE_HOST,))
    parsed_apk = urllib.parse.urlsplit(apk_url)
    if parsed_apk.query:
        raise UpdateServiceError("apkUrl 不能包含查询参数")
    expected_prefix = "/%s/releases/download/" % repo
    if not parsed_apk.path.startswith(expected_prefix):
        raise UpdateServiceError("apkUrl 不是公开 Release 下载地址")
    if urllib.parse.unquote(parsed_apk.path.rsplit("/", 1)[-1]) != apk_name:
        raise UpdateServiceError("apkUrl 与 APK 资产不一致")

    sha256 = _require_text(manifest.get("sha256"), "sha256", 64)
    if not _SHA256.match(sha256):
        raise UpdateServiceError("sha256 必须是 64 位小写十六进制")
    size = _require_int(manifest.get("size"), "size", 1, MAX_APK_BYTES)
    notes = _require_text(manifest.get("notes"), "notes", MAX_NOTES_CHARS, required=False)
    published_at = _require_text(manifest.get("publishedAt"), "publishedAt", 64, required=False)

    return {
        "channel": channel,
        "versionCode": version_code,
        "versionName": version_name,
        "minVersionCode": min_version_code,
        "apkUrl": apk_url,
        "sha256": sha256,
        "size": size,
        "notes": notes,
        "publishedAt": published_at,
    }


def _fetch_channel(channel: str) -> Optional[Dict[str, Any]]:
    repo = _repo()
    raw = _http_get(RELEASES_URL.format(repo=repo), RELEASES_MAX_BYTES, (GITEE_HOST,))
    releases = _decode_json(raw, "Release 列表")
    if not isinstance(releases, list):
        raise UpdateServiceError("Release 列表必须是数组")
    want_prerelease = channel == "beta"
    candidates = [
        item for item in releases
        if isinstance(item, dict) and isinstance(item.get("prerelease"), bool)
        and item.get("prerelease") == want_prerelease
    ]
    # Gitee 的 releases 列表不保证最新在前；按创建时间取最新，避免回退到旧版本。
    candidates.sort(
        key=lambda item: str(item.get("created_at") or item.get("published_at") or ""),
        reverse=True,
    )
    release = candidates[0] if candidates else None
    if release is None:
        logger.info("update channel=%s 没有可用 Release", channel)
        return None

    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag or len(tag) > 128:
        raise UpdateServiceError("Release tag 不合法")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise UpdateServiceError("Release 缺少资产列表")
    names = [item.get("name") for item in assets if isinstance(item, dict)]
    if "update.json" not in names:
        raise UpdateServiceError("Release 缺少 update.json 资产")

    manifest_url = "https://gitee.com/%s/releases/download/%s/update.json" % (
        repo,
        urllib.parse.quote(tag, safe=""),
    )
    manifest_raw = _http_get(manifest_url, MANIFEST_MAX_BYTES, ASSET_HOSTS)
    manifest = _decode_json(manifest_raw, "update.json")
    validated = _validate_manifest(manifest, channel, want_prerelease, names, repo)
    if tag != "v" + validated["versionName"]:
        raise UpdateServiceError("Release tag 与 versionName 不一致")
    logger.info("update channel=%s tag=%s versionCode=%s", channel, tag, validated["versionCode"])
    return validated


def _cached_result(channel: str, cached: Dict[str, Any]) -> Dict[str, Any]:
    if cached.get("payload") is None:
        raise ApiError(E_NOT_FOUND, "当前渠道暂无可用版本")
    return dict(cached["payload"])


def get_update(channel: str) -> Dict[str, Any]:
    """返回指定渠道的最新版本；缓存命中不重复请求 Gitee。"""
    normalized = (channel or "").strip().lower()
    if normalized not in CHANNELS:
        raise ApiError(E_PARAM, "渠道参数必须是 stable 或 beta")
    if not config.APP_UPDATE_ENABLED:
        raise ApiError(E_NOT_FOUND, "更新服务未启用")

    ttl = max(0, int(config.APP_UPDATE_CACHE_TTL_SECONDS))
    stale = max(ttl, int(config.APP_UPDATE_STALE_SECONDS))
    with _lock:
        cached = _cache.get(normalized)
        if cached is not None and _now() - cached["at"] < ttl:
            logger.info("update channel=%s cache=hit", normalized)
            return _cached_result(normalized, cached)

    with _channel_locks[normalized]:
        with _lock:
            cached = _cache.get(normalized)
            if cached is not None and _now() - cached["at"] < ttl:
                logger.info("update channel=%s cache=hit", normalized)
                return _cached_result(normalized, cached)
        started = _now()
        try:
            payload = _fetch_channel(normalized)
        except Exception as error:
            with _lock:
                cached = _cache.get(normalized)
            if cached is not None and _now() - cached["at"] <= stale:
                logger.warning("update channel=%s 上游失败，返回旧缓存：%s", normalized, error)
                return _cached_result(normalized, cached)
            logger.warning("update channel=%s 上游失败：%s", normalized, error)
            raise ApiError(E_UPSTREAM, "更新服务暂时不可用，请稍后重试")
        with _lock:
            _cache[normalized] = {"at": _now(), "payload": payload}
        logger.info(
            "update channel=%s fetched=1 elapsed_ms=%d",
            normalized,
            int((_now() - started) * 1000),
        )
        return _cached_result(normalized, _cache[normalized])

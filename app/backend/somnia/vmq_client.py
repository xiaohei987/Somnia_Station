"""Small server-side client for the pinned Vmq Java HTTP API.

An exception never proves that a mutating request did not reach Vmq. Callers
must keep the payment and amount reserved and reconcile externally.
"""
from __future__ import annotations

import json
import time
import hmac
import hashlib
import secrets
from http.cookiejar import CookieJar
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPCookieProcessor, Request, build_opener

from .vmq_protocol import _sign, cents_to_yuan, create_signature


class VmqError(Exception):
    pass


class VmqSyncUncertain(VmqError):
    """The write may have reached Vmq; an operator must reconcile it."""


class VmqCodeMismatch(VmqError):
    """The decoded code differs from the identity approved by the operator."""


class VmqImageInvalid(VmqError):
    """The image could not be decoded by Vmq."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class VmqClient:
    def __init__(self, base_url, key, transport=None):
        parsed = urlsplit(base_url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('invalid Vmq base URL')
        if not key:
            raise ValueError('missing Vmq communication key')
        self.base_url = base_url.rstrip('/')
        self._key = key
        self._transport = transport or self._request

    def _request(self, path, params):
        body = urlencode(params).encode('utf-8')
        request = Request(self.base_url + path, data=body, method='POST')
        try:
            with build_opener(_NoRedirect()).open(request, timeout=8) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError('response too large')
            return json.loads(raw.decode('utf-8'), parse_float=str)
        except Exception as exc:
            # Do not expose request URLs, signatures or remote response bodies.
            raise VmqError('Vmq 请求失败或响应无效，结果需核对') from exc

    def _call(self, path, params):
        result = self._transport(path, params)
        if not isinstance(result, dict) or result.get('code') != 1:
            raise VmqError('Vmq 未确认请求，结果需核对')
        return result.get('data')

    def create(self, checkout_id, channel, cents, notify_url):
        amount = cents_to_yuan(cents)
        return self._call('/createOrder', {
            'payId': checkout_id, 'param': checkout_id, 'type': str(channel),
            'price': amount, 'notifyUrl': notify_url, 'isHtml': '0',
            'sign': create_signature(checkout_id, checkout_id, channel, amount, self._key),
        })

    def close(self, order_id):
        if not order_id:
            raise ValueError('missing external order id')
        return self._call('/closeOrder', {'orderId': order_id, 'sign': _sign((order_id,), self._key)})

    def state(self):
        timestamp = str(int(time.time() * 1000))
        return self._call('/getState', {'t': timestamp, 'sign': _sign((timestamp,), self._key)})

    def listener_heartbeat(self):
        """Report a connected listener using the pinned Vmq protocol."""
        timestamp = str(int(time.time() * 1000))
        return self._call('/appHeart', {'t': timestamp, 'sign': _sign((timestamp,), self._key)})

    def listener_push(self, channel, cents, timestamp_ms=None):
        """Submit one receipt clue; callers must persist its send state first.

        Any error, including an explicit error response, may follow an upstream
        order update. Never retry without an independent reconciliation.
        """
        if isinstance(channel, bool) or channel not in (1, 2):
            raise ValueError('invalid channel')
        amount = cents_to_yuan(cents)
        if timestamp_ms is not None and (type(timestamp_ms) is not int or timestamp_ms <= 0):
            raise ValueError('invalid listener timestamp')
        timestamp = str(timestamp_ms if timestamp_ms is not None else int(time.time() * 1000))
        return self._call('/appPush', {
            'type': str(channel), 'price': amount, 't': timestamp,
            'sign': _sign((str(channel), amount, timestamp), self._key),
        })

    def order(self, order_id):
        if not order_id:
            raise ValueError('missing external order id')
        return self._call('/getOrder', {'orderId': order_id})


class VmqAdmin:
    """Short-lived Vmq admin session; passwords never stored or returned."""

    def __init__(self, base_url, key):
        VmqClient(base_url, key)  # reuse URL and key validation
        self.base_url, self._key = base_url.rstrip('/'), key
        self._opener = build_opener(_NoRedirect(), HTTPCookieProcessor(CookieJar()))

    def _post(self, path, params=None, image=None):
        if image is None:
            body = urlencode(params or {}).encode('utf-8')
            headers = {}
        else:
            boundary = 'somnia' + secrets.token_hex(16)
            body = (('--' + boundary + '\r\nContent-Disposition: form-data; name="file"; filename="code.png"\r\n'
                     'Content-Type: application/octet-stream\r\n\r\n').encode('ascii') + image +
                    ('\r\n--' + boundary + '--\r\n').encode('ascii'))
            headers = {'Content-Type': 'multipart/form-data; boundary=' + boundary}
        try:
            request = Request(self.base_url + path, data=body, headers=headers, method='POST')
            with self._opener.open(request, timeout=8) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError('response too large')
            result = json.loads(raw.decode('utf-8'))
            if not isinstance(result, dict) or result.get('code') != 1:
                raise ValueError('Vmq rejected request')
            return result.get('data')
        except Exception as exc:
            raise VmqError('Vmq 管理接口请求失败，请检查账号、配置和网络') from exc

    def sync_codes(self, user, password, wechat_image, alipay_image, expected_digests=None):
        if not user or not password or (not (wechat_image or alipay_image) and expected_digests is None):
            raise VmqError('缺少 Vmq 管理账号或收款码图片')
        self._post('/login', {'user': user, 'pass': password})
        settings = self._post('/admin/getSettings')
        required = ('user', 'pass', 'notifyUrl', 'returnUrl', 'key', 'wxpay', 'zfbpay', 'close', 'payQf')
        if not isinstance(settings, dict) or any(not isinstance(settings.get(k), str) for k in required):
            raise VmqError('Vmq 设置不完整，不能安全同步')
        if not hmac.compare_digest(settings['key'].encode('utf-8'), self._key.encode('utf-8')):
            raise VmqError('通信密钥与 Vmq 设置不一致')
        values = {k: settings[k] for k in required}
        for field, image in (('wxpay', wechat_image), ('zfbpay', alipay_image)):
            if image:
                try:
                    decoded = self._post('/deQrcode2', image=image)
                except VmqError as exc:
                    raise VmqImageInvalid('图片无法识别或解码服务不可用') from exc
                if not isinstance(decoded, str) or not decoded.strip() or len(decoded) > 4096:
                    raise VmqImageInvalid('二维码识别失败')
                values[field] = decoded
        if expected_digests is not None:
            for field, digest in zip(('wxpay', 'zfbpay'), expected_digests):
                if digest is None:
                    continue  # 未启用的渠道不参与校验，也不修改远端留存码。
                actual = hashlib.sha256(values[field].encode('utf-8')).hexdigest()
                if not digest or not hmac.compare_digest(actual, digest):
                    raise VmqCodeMismatch('收款码与部署方核验的账号不一致')
        if wechat_image or alipay_image:
            try:
                self._post('/admin/saveSetting', values)
            except VmqError as exc:
                raise VmqSyncUncertain('Vmq 写入结果未知') from exc
        try:
            saved = self._post('/admin/getSettings')
        except VmqError as exc:
            raise VmqSyncUncertain('Vmq 回读结果未知') from exc
        if not isinstance(saved, dict) or any(saved.get(k) != values[k] for k in required):
            raise VmqSyncUncertain('Vmq 收款码同步结果无法验证')
        return {'wechat': values['wxpay'], 'alipay': values['zfbpay']}

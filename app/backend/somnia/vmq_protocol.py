"""Vmq Java protocol primitives; callers must persist and reconcile payment state.

Reviewed against szvone/Vmq f0b0f29fac51a1b600dd8c2f215ee812cf8f5905.
These helpers do not establish that a transfer actually reached the intended account.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from typing import Mapping


_AMOUNT = re.compile(r"^(0|[1-9][0-9]*)(?:\.([0-9]+))?(?:[eE]([+-]?[0-9]+))?$")


def cents_to_yuan(cents: int) -> str:
    if isinstance(cents, bool) or not isinstance(cents, int) or cents <= 0:
        raise ValueError("amount must be positive integer cents")
    return "%d.%02d" % divmod(cents, 100)


def yuan_to_cents(value: str) -> int:
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("invalid yuan amount")
    match = _AMOUNT.fullmatch(value)
    if not match:
        raise ValueError("invalid yuan amount")
    whole, fraction, exponent = match.group(1), match.group(2) or '', int(match.group(3) or '0')
    if abs(exponent) > 30:
        raise ValueError("invalid yuan amount")
    digits = int(whole + fraction)
    shift = exponent - len(fraction) + 2
    if shift >= 0:
        cents = digits * (10 ** shift)
    else:
        cents, remainder = divmod(digits, 10 ** -shift)
        if remainder:
            raise ValueError("fractional cents")
    if cents > 9223372036854775807:
        raise ValueError("amount exceeds database limit")
    return cents


def _sign(parts, key: str) -> str:
    if not key:
        raise ValueError("empty communication key")
    return hashlib.md5(("".join(parts) + key).encode("utf-8")).hexdigest()


def create_signature(pay_id: str, param: str, channel: int, amount: str, key: str) -> str:
    if not pay_id or isinstance(channel, bool) or channel not in (1, 2) or yuan_to_cents(amount) <= 0:
        raise ValueError("invalid order")
    return _sign((pay_id, param, str(channel), amount), key)


def verify_callback(fields: Mapping[str, str], key: str) -> bool:
    """Verify raw callback strings before parsing amounts; no business checks implied."""
    names = ("payId", "param", "type", "price", "reallyPrice", "sign")
    if any(not isinstance(fields.get(name), str) for name in names):
        return False
    if not fields["payId"] or fields["type"] not in ("1", "2"):
        return False
    try:
        if yuan_to_cents(fields["price"]) <= 0 or yuan_to_cents(fields["reallyPrice"]) <= 0:
            return False
        expected = _sign(tuple(fields[name] for name in names[:-1]), key)
    except ValueError:
        return False
    if not re.fullmatch(r"[0-9a-f]{32}", fields["sign"]):
        return False
    return hmac.compare_digest(expected, fields["sign"])


def verify_remote_paid(order, checkout) -> bool:
    """Require Vmq's independently fetched order to already report payment.

    getOrder is unauthenticated upstream, so the Vmq connection itself must be
    protected; this additional check is not an official bank receipt.
    """
    try:
        return bool(isinstance(order, dict)
                    and order.get('orderId') == checkout['external_order_id']
                    and order.get('payId') == checkout['id']
                    and order.get('payType') == checkout['channel']
                    and type(order.get('state')) is int and order.get('state') in (1, 2)
                    and yuan_to_cents(str(order['price'])) == checkout['total_cents']
                    and yuan_to_cents(str(order['reallyPrice'])) == checkout['total_cents'])
    except (KeyError, TypeError, ValueError):
        return False


def verify_remote_identity(order, checkout, order_id) -> bool:
    """Match a remote order before an operator attempts to close it."""
    try:
        return bool(isinstance(order, dict) and order.get('orderId') == order_id
                    and order.get('payId') == checkout['id']
                    and type(order.get('payType')) is int and order['payType'] == checkout['channel']
                    and type(order.get('state')) is int and order['state'] in (-1, 0, 1, 2)
                    and yuan_to_cents(str(order['price'])) == checkout['total_cents']
                    and yuan_to_cents(str(order['reallyPrice'])) > 0)
    except (KeyError, TypeError, ValueError):
        return False

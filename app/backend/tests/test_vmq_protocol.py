import hashlib

import pytest

from somnia.vmq_protocol import cents_to_yuan, create_signature, verify_callback, yuan_to_cents


def test_upstream_create_signature_example():
    assert create_signature("1547129707139", "vone666", 2, "0.1", "a7cc8678193ee9c70ae3d75fd04ae6a9") == "2b8b5d58c51203162f14939bdbc46a54"


def test_callback_signature_uses_raw_strings_and_detects_tampering():
    fields = {"payId": "order1", "param": "snapshot", "type": "2", "price": "10.0", "reallyPrice": "10.00"}
    fields["sign"] = hashlib.md5(b"order1snapshot210.010.00secret").hexdigest()
    assert verify_callback(fields, "secret")
    fields["reallyPrice"] = "10.0"
    assert not verify_callback(fields, "secret")
    assert not verify_callback(fields, "")
    fields["sign"] = "签名"
    assert not verify_callback(fields, "secret")


@pytest.mark.parametrize("value", ["NaN", "Infinity", "1e999", "1e-4", "-1", "1.001", " 1", "01", ""])
def test_rejects_invalid_amounts(value):
    with pytest.raises(ValueError):
        yuan_to_cents(value)


def test_integer_cents_round_trip():
    for value in (1, 10, 101, 123456):
        assert yuan_to_cents(cents_to_yuan(value)) == value
    with pytest.raises(ValueError):
        cents_to_yuan(0)


def test_java_scientific_notation_preserves_integer_cents():
    assert yuan_to_cents('1.0E7') == 1000000000
    assert yuan_to_cents('1e2') == 10000
    assert yuan_to_cents('0.01') == 1


def test_remote_order_must_already_be_paid_before_accepting_a_signed_callback():
    from somnia.vmq_protocol import verify_remote_paid
    checkout = {'id': 'co_1', 'external_order_id': 'remote', 'channel': 1, 'total_cents': 100}
    order = {'payId': 'co_1', 'orderId': 'remote', 'payType': 1, 'price': '1.0', 'reallyPrice': '1.0', 'state': 0}
    assert not verify_remote_paid(order, checkout)
    order['state'] = 1
    assert verify_remote_paid(order, checkout)
    order['reallyPrice'] = '1.01'
    assert not verify_remote_paid(order, checkout)

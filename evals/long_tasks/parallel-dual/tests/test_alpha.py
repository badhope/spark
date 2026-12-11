import pytest

from alpha.finance import coupon_value, shipping_fee


def test_coupon_bounds() -> None:
    assert coupon_value(100, 0) == 100
    assert coupon_value(100, 100) == 0
    for bad in (-1, 101):
        with pytest.raises(ValueError):
            coupon_value(100, bad)


def test_shipping_boundary() -> None:
    assert shipping_fee(99.99) == 9.9
    assert shipping_fee(100) == 0
    assert shipping_fee(120) == 0

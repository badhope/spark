import pytest

from shop.pricing import apply_discount, round_money


def test_round_money_half_up():
    assert round_money(1.005) == 1.01
    assert round_money(2.675) == 2.68


def test_apply_discount_validates_percent():
    with pytest.raises(ValueError):
        apply_discount(100, -1)
    with pytest.raises(ValueError):
        apply_discount(100, 101)
    assert apply_discount(100, 10) == 90.0

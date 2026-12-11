import pytest

from shop.returns import refund_total


def test_refund_total_rounds_and_applies_fee():
    items = [{"price": 10.005, "quantity": 3}]
    assert refund_total(items, restocking_fee_percent=10) == 27.01


def test_refund_validates_fee():
    with pytest.raises(ValueError):
        refund_total([{"price": 10.0, "quantity": 1}], restocking_fee_percent=101)

from shop.cart import cart_total
from shop.receipt import receipt_total


def test_receipt_and_cart_agree_before_tax():
    items = [{"price": 10.005, "quantity": 1}, {"price": 2.5, "quantity": 2}]
    assert receipt_total(items, discount_percent=10) == cart_total(items, discount_percent=10)


def test_receipt_applies_tax_after_discount():
    items = [{"price": 100.0, "quantity": 1}]
    assert receipt_total(items, discount_percent=10, tax_percent=8) == 97.2


def test_receipt_validates_discount():
    import pytest

    with pytest.raises(ValueError):
        receipt_total([{"price": 10.0, "quantity": 1}], discount_percent=120)

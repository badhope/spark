from shop.cart import cart_total


def test_cart_total_applies_discount_and_rounds():
    items = [{"price": 19.99, "quantity": 2}, {"price": 5.005, "quantity": 1}]
    assert cart_total(items, discount_percent=10) == 40.49


def test_cart_total_validates_discount():
    import pytest

    with pytest.raises(ValueError):
        cart_total([{"price": 10.0, "quantity": 1}], discount_percent=-5)

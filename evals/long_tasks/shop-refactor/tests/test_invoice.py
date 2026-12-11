import pytest

from shop.invoice import invoice_total
from shop.receipt import receipt_total


def test_invoice_and_receipt_agree_on_tax_and_discount():
    items = [{"price": 50.005, "quantity": 2}, {"price": 9.995, "quantity": 1}]
    assert invoice_total(items, discount_percent=5, tax_percent=6) == receipt_total(
        items, discount_percent=5, tax_percent=6
    )


def test_invoice_validates_discount():
    with pytest.raises(ValueError):
        invoice_total([{"price": 10.0, "quantity": 1}], discount_percent=-1)

"""Receipt total calculation."""

from .pricing import round_money


def receipt_total(items: list[dict], discount_percent: float = 0, tax_percent: float = 0) -> float:
    subtotal = sum(item["price"] * item["quantity"] for item in items)
    discounted = round(subtotal * (1 - discount_percent / 100), 2)
    tax = discounted * tax_percent / 100
    return round(discounted + tax, 2)

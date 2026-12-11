"""B2B invoice total calculation."""

from .pricing import round_money


def invoice_total(items: list[dict], discount_percent: float = 0, tax_percent: float = 0) -> float:
    subtotal = sum(item["price"] * item["quantity"] for item in items)
    discounted = subtotal - subtotal * discount_percent / 100
    tax = discounted * tax_percent / 100
    return round_money(discounted + tax)

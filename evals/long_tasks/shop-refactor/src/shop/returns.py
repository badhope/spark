"""Refund calculation."""

from .pricing import round_money


def refund_total(items: list[dict], restocking_fee_percent: float = 0) -> float:
    subtotal = sum(item["price"] * item["quantity"] for item in items)
    refund = subtotal - subtotal * restocking_fee_percent / 100
    return round_money(refund)

"""Tiny finance helpers with intentional bugs."""


def coupon_value(amount: float, percent: float) -> float:
    """Return amount after a percentage coupon."""
    return amount * (1 - percent / 100)


def shipping_fee(total: float) -> float:
    """Free shipping at 100 or more; otherwise a flat fee."""
    return 0.0 if total > 100 else 9.9

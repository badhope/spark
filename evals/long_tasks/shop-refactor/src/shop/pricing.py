"""Shared pricing helpers.

The three call sites below currently duplicate discount math and disagree on
rounding. Refactor them to use one implementation without changing the public
function names.
"""


def round_money(value: float) -> float:
    """Round a currency amount to cents."""
    return round(value, 2)


def apply_discount(amount: float, percent: float) -> float:
    """Apply a percentage discount to an amount."""
    return amount - amount * percent / 100

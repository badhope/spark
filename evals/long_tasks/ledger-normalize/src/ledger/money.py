"""Money parsing."""

from decimal import Decimal


def parse_amount(text: str) -> Decimal:
    """Parse a currency string such as ``$1,234.50``."""
    return Decimal(text.replace("$", "").replace(",", ""))

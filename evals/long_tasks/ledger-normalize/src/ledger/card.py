"""Card statement importer."""

from decimal import Decimal


def card_total(rows: list[dict]) -> Decimal:
    total = Decimal("0")
    for row in rows:
        total += Decimal(row["amount"].replace("$", "").replace(",", ""))
    return total

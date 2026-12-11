"""Bank statement importer."""

from decimal import Decimal


def bank_total(rows: list[dict]) -> Decimal:
    total = Decimal("0")
    for row in rows:
        total += Decimal(row["amount"].replace("$", "").replace(",", ""))
    return total

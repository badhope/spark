"""Summary report."""


def report_total(rows: list[dict]) -> float:
    return sum(float(row["amount"].replace("$", "").replace(",", "")) for row in rows)

from datetime import date
from decimal import Decimal

from ledger.dates import parse_date
from ledger.money import parse_amount


def test_parse_amount_plain_and_grouped():
    assert parse_amount("$1,234.50") == Decimal("1234.50")


def test_parse_amount_parentheses_are_negative():
    assert parse_amount("($1,234.50)") == Decimal("-1234.50")


def test_parse_date_accepts_iso_and_slash():
    assert parse_date("2026-12-11") == date(2026, 12, 11)
    assert parse_date("2026/12/11") == date(2026, 12, 11)

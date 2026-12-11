from decimal import Decimal

from ledger.bank import bank_total
from ledger.card import card_total
from ledger.report import report_total


ROWS = [{"amount": "$1,234.50"}, {"amount": "($234.50)"}]


def test_bank_and_card_agree():
    assert bank_total(ROWS) == card_total(ROWS) == Decimal("1000.00")


def test_report_uses_same_amount_contract():
    assert report_total(ROWS) == Decimal("1000.00")

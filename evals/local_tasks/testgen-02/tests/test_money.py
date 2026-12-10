from src.money import format_cents


def test_zero():
    assert format_cents(0) == '$0.00'


def test_cents():
    assert format_cents(99) == '$0.99'


def test_dollar():
    assert format_cents(100) == '$1.00'


def test_negative():
    assert format_cents(-150) == '-$1.50'

from src.parse import parse_int


def test_number():
    assert parse_int('42') == 42


def test_blank():
    assert parse_int('') is None

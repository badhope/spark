from src.greet import greet


def test_name():
    assert greet('Ada') == 'Hello, Ada!'


def test_none():
    assert greet(None) == 'Hello, stranger!'

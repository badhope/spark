from src.calc import add, apply, sub


def test_add():
    assert add(2, 3) == 5


def test_sub():
    assert sub(5, 3) == 2


def test_apply():
    assert apply('add', 2, 3) == 5
    assert apply('sub', 5, 3) == 2

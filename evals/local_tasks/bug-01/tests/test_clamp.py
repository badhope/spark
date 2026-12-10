from src.clamp import clamp


def test_inside():
    assert clamp(3, 0, 5) == 3


def test_above():
    assert clamp(10, 0, 5) == 5


def test_below():
    assert clamp(-1, 0, 5) == 0

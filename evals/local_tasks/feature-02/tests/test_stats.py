from src.stats import mean, sum_values


def test_sum():
    assert sum_values([1, 2, 3]) == 6


def test_mean():
    assert mean([1, 2, 3]) == 2


def test_empty():
    assert mean([]) is None

from src.textutil import is_palindrome


def test_empty():
    assert is_palindrome('')


def test_single():
    assert is_palindrome('a')


def test_true():
    assert is_palindrome('A man, a plan, a canal: Panama')


def test_false():
    assert not is_palindrome('spark')

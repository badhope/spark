from src.files import read_text
from main import main


def test_read(tmp_path):
    target = tmp_path / 'a.txt'
    target.write_text('hello', encoding='utf-8')
    assert read_text(target) == 'hello'


def test_main_missing():
    assert main([]) == 1

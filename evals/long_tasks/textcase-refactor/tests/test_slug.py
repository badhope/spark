from textcase.slug import slugify

def test_accented_text_is_ascii_folded():
    assert slugify("Crème Brûlée") == "creme-brulee"

def test_punctuation_and_runs_collapse():
    assert slugify("Hello,   World!") == "hello-world"

def test_empty_or_symbol_only_is_n_a():
    assert slugify("  ---  ") == "n-a"

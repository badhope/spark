from beta.text import initials, slugify


def test_slugify_collapses_separators() -> None:
    assert slugify("  Hello   World  ") == "hello-world"
    assert slugify("A--B") == "a-b"
    assert slugify(" already-good ") == "already-good"


def test_initials_uppercase() -> None:
    assert initials("ada lovelace") == "AL"
    assert initials("grace brewster hopper") == "GBH"

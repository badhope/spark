from textcase.blog import blog_slug
from textcase.cms import cms_slug
from textcase.search import search_slug
from textcase.urls import canonical_slug

def test_blog_slug_folds_accents():
    assert blog_slug("Crème Brûlée") == "creme-brulee"

def test_cms_slug_strips_punctuation():
    assert cms_slug("Hello, World!") == "hello-world"

def test_search_slug_handles_symbols():
    assert search_slug("  -- ") == "n-a"

def test_canonical_slug_folds_accents():
    assert canonical_slug("Über") == "uber"

def test_sitemap_slug_folds_accents():
    from textcase.sitemap import sitemap_slug

    assert sitemap_slug("Über") == "uber"

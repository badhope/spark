"""Slug generation."""


def slugify(text: str) -> str:
    """Convert text to a URL slug."""
    return text.lower().replace(" ", "-")

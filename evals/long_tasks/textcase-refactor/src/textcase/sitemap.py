"""Sitemap URL helper."""


def sitemap_slug(location: str) -> str:
    return location.lower().replace(" ", "-")

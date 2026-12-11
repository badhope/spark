"""Canonical URL helper."""


def canonical_slug(path: str) -> str:
    return path.lower().replace(" ", "-")

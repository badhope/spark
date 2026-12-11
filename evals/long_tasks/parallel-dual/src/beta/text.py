"""Tiny text helpers with intentional bugs."""


def slugify(value: str) -> str:
    """Make a URL slug."""
    return value.lower().replace(" ", "-")


def initials(name: str) -> str:
    """Return the initials of a person's name."""
    return "".join(part[0] for part in name.split())

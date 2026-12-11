"""Search URL helper."""


def search_slug(query: str) -> str:
    return query.lower().replace(" ", "-")

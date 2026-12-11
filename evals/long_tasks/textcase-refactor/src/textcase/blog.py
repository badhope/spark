"""Blog URL helper."""


def blog_slug(title: str) -> str:
    return title.lower().replace(" ", "-")

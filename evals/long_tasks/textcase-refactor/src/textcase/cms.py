"""CMS URL helper."""


def cms_slug(title: str) -> str:
    return title.strip().lower().replace(" ", "-")

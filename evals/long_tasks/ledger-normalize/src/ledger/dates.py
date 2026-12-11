"""Date parsing."""

from datetime import date, datetime


def parse_date(text: str) -> date:
    """Parse an ISO date."""
    return datetime.strptime(text, "%Y-%m-%d").date()

"""
backend/intent/temporal.py — Resolves natural language time references to absolute datetime.
Uses dateparser for heavy lifting.
"""
import dateparser
from datetime import datetime
from typing import Optional


def resolve_date(text: str) -> Optional[datetime]:
    """
    Parses strings like "today", "yesterday", "2 days ago", "last week", "jan 5"
    into a timezone-naive UTC datetime (midnight of that day).
    """
    # dateparser handles most conversational dates
    # We set settings to prefer past dates if ambiguous (e.g., "Monday" -> last Monday)
    dt = dateparser.parse(
        text,
        settings={"PREFER_DATES_FROM": "past", "TIMEZONE": "UTC"}
    )
    if not dt:
        return None
        
    text_lower = text.lower()
    if "hour" in text_lower or "minute" in text_lower:
        return dt.replace(tzinfo=None)
    
    # Snap to midnight to make it a pure calendar date filter for day queries
    return dt.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)

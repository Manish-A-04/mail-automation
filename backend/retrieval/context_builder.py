"""
backend/retrieval/context_builder.py — Formats retrieved emails to fit the LLM token budget.
Prioritizes summaries. Only includes full bodies if drafting or explicitly required.
"""
import logging
from typing import List

from backend.db.models import Email
from config.settings import settings

logger = logging.getLogger(__name__)


def _estimate_tokens(text: str) -> int:
    """Super rough estimate: 1 token ~= 4 chars."""
    return len(text) // 4


def build_context(emails: List[Email], action: str, is_thread: bool = False) -> str:
    """
    Build context string for the LLM.
    Action == "draft": Include full bodies (truncated) to understand context.
    Action == "summarize" / "insights": Use pre-generated summaries to save tokens.
    """
    if not emails:
        return ""

    context_parts = []
    current_tokens = 0
    max_tokens = settings.max_context_tokens

    # Sort chronological for threads, else keep ranking order
    if is_thread:
        emails = sorted(emails, key=lambda e: e.timestamp)

    for i, e in enumerate(emails):
        # Header
        date_str = e.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        part = f"[{i+1}] Date: {date_str} | From: {e.sender} | Subject: {e.subject}\n"

        # Content strategy
        if action in ("draft", "summarize") or not e.summary:
            # Full body (truncated to prevent massive individual limits)
            body_txt = (e.body or "").strip()[:800]
            part += f"Body:\n{body_txt}\n\n"
        else:
            # Summary only
            part += f"Summary: {e.summary.summary_text}\n\n"

        est = _estimate_tokens(part)
        
        # Stop adding if we blow the budget (unless it's the very first email)
        if current_tokens + est > max_tokens and len(context_parts) > 0:
            logger.info("Context builder hit token budget (%d > %d). Dropped %d emails.", 
                        current_tokens + est, max_tokens, len(emails) - len(context_parts))
            break
            
        context_parts.append(part)
        current_tokens += est

    return "".join(context_parts)

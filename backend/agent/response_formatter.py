"""
backend/agent/response_formatter.py — Formats output into Markdown and JSON chunks for SSE.
"""
import json
from typing import List
from datetime import datetime

from backend.db.models import Email


def format_email_list(emails: List[Email]) -> str:
    """Formats structured list results (Tier 0) safely into Markdown."""
    if not emails:
        return "No emails found matching your request."

    lines = [f"Found {len(emails)} emails:\n"]
    for i, e in enumerate(emails):
        # Format date nicely
        dt_str = e.timestamp.strftime("%b %d, %H:%M")
        subject = e.subject or "(No Subject)"
        lines.append(f"{i+1}. **{e.sender}** ({dt_str}) — {subject}")
    
    return "\n".join(lines)


def format_sse_chunk(chunk_type: str, data: any) -> str:
    """
    Format for Server-Sent Events (SSE).
    chunk_type: 
      - 'status' (progress UI updates)
      - 'text' (LLM tokens or final markdown)
      - 'done' (end stream)
    """
    payload = json.dumps({"type": chunk_type, "content": data})
    return f"data: {payload}\n\n"

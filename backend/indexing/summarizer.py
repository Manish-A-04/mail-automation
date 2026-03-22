"""
backend/indexing/summarizer.py — Generate per-email summaries using Ollama phi3.5:4b.
Ultra-short prompts. Batched to control VRAM pressure.
"""
from __future__ import annotations
import logging
from typing import List, Tuple

import ollama

from config.settings import settings

logger = logging.getLogger(__name__)

_SUMMARY_PROMPT = """Summarize this email in 1-2 sentences. Be concise. Only the key point.

From: {sender}
Subject: {subject}
Body: {body}

Summary:"""

_MAX_BODY_CHARS = 1200  # Trim body before sending to LLM


def summarize_email(sender: str, subject: str, body: str) -> str:
    """Generate a 1-2 sentence summary for a single email."""
    trimmed_body = body[:_MAX_BODY_CHARS].strip()
    prompt = _SUMMARY_PROMPT.format(sender=sender, subject=subject, body=trimmed_body)
    try:
        response = ollama.generate(
            model=settings.ollama_model,
            prompt=prompt,
            options={"temperature": 0.1, "num_predict": 80, "stop": ["\n\n"]},
        )
        return response["response"].strip()
    except Exception as e:
        logger.warning("Summarization failed: %s", e)
        return ""


def batch_summarize(
    emails: List[Tuple[int, str, str, str]],  # (email_id, sender, subject, body)
    batch_size: int = 5,
) -> List[Tuple[int, str]]:
    """
    Summarize a batch of emails.
    Returns list of (email_id, summary_text).
    Processes in batches of `batch_size` to limit VRAM pressure.
    """
    results = []
    total = len(emails)
    for i in range(0, total, batch_size):
        chunk = emails[i:i + batch_size]
        for email_id, sender, subject, body in chunk:
            summary = summarize_email(sender, subject, body)
            results.append((email_id, summary))
        logger.info("Summarized %d/%d emails", min(i + batch_size, total), total)
    return results

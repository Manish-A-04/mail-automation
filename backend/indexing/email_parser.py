"""
backend/indexing/email_parser.py — Parse raw MIME email bytes into structured dict.
Handles encoding, multipart, thread extraction via headers.
"""
from __future__ import annotations
import email
import email.policy
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
from typing import Optional

logger = logging.getLogger(__name__)


def _decode_header_value(raw: str) -> str:
    """Decode RFC2047-encoded header value to plain string."""
    parts = []
    for fragment, charset in decode_header(raw):
        if isinstance(fragment, bytes):
            try:
                parts.append(fragment.decode(charset or "utf-8", errors="replace"))
            except (LookupError, UnicodeDecodeError):
                parts.append(fragment.decode("utf-8", errors="replace"))
        else:
            parts.append(fragment)
    return " ".join(parts).strip()


def _extract_body(msg: email.message.Message) -> str:
    """Extract plaintext body from MIME message (prefer text/plain)."""
    body_parts = []

    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition", ""))
            if ctype == "text/plain" and "attachment" not in disp:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset("utf-8") or "utf-8"
                    body_parts.append(payload.decode(charset, errors="replace"))
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset("utf-8") or "utf-8"
            body_parts.append(payload.decode(charset, errors="replace"))

    return "\n".join(body_parts).strip()


def _normalize_address(addr: str) -> str:
    return addr.strip().lower()


def _derive_thread_id(msg: email.message.Message, message_id: str) -> str:
    """
    Derive thread_id from References / In-Reply-To headers.
    If neither present, use the message_id itself (starts a new thread).
    """
    references = msg.get("References", "")
    in_reply_to = msg.get("In-Reply-To", "")

    # Use the first message-id in References as the canonical thread root
    all_refs = (references + " " + in_reply_to).strip()
    ids = re.findall(r"<[^>]+>", all_refs)
    if ids:
        root = ids[0].strip("<>")
        return hashlib.md5(root.encode()).hexdigest()[:16]

    # No thread headers — this message starts its own thread
    return hashlib.md5(message_id.encode()).hexdigest()[:16]


def parse_raw_email(raw_bytes: bytes, uid: Optional[int] = None) -> Optional[dict]:
    """
    Parse raw email bytes into a structured dict ready for DB insertion.
    Returns None if parsing fails catastrophically.
    """
    try:
        msg = email.message_from_bytes(raw_bytes, policy=email.policy.compat32)
    except Exception as e:
        logger.warning("Failed to parse email bytes: %s", e)
        return None

    # Message-ID
    raw_mid = msg.get("Message-ID", "")
    message_id = raw_mid.strip("<>").strip() or hashlib.md5(raw_bytes[:200]).hexdigest()

    # Sender
    raw_from = _decode_header_value(msg.get("From", ""))
    sender_name, sender_addr = parseaddr(raw_from)
    sender_addr = _normalize_address(sender_addr) or raw_from.strip()
    sender_name = sender_name.strip()

    # Recipients
    raw_to = _decode_header_value(msg.get("To", ""))
    recipients = [_normalize_address(a) for _, a in [parseaddr(r) for r in raw_to.split(",")]]

    # Subject
    subject = _decode_header_value(msg.get("Subject", "(no subject)"))

    # Timestamp
    raw_date = msg.get("Date", "")
    try:
        dt = parsedate_to_datetime(raw_date)
        # Normalize to UTC-naive
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        timestamp = dt
    except Exception:
        timestamp = datetime.utcnow()

    # Body
    body = _extract_body(msg)

    # Thread
    thread_id = _derive_thread_id(msg, message_id)

    # Attachments check
    has_attachments = any(
        part.get_content_disposition() == "attachment"
        for part in msg.walk()
    )

    return {
        "message_id": message_id,
        "uid": uid,
        "sender": sender_addr,
        "sender_name": sender_name,
        "recipients": recipients,
        "subject": subject,
        "body": body,
        "timestamp": timestamp,
        "thread_id": thread_id,
        "folder": "INBOX",
        "is_read": False,
        "has_attachments": has_attachments,
    }

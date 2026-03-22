"""
backend/indexing/smtp_sender.py — Lightweight SMTP email sender (stdlib only).
Uses credentials stored in SQLite (same as IMAP credentials).
Supports Gmail SMTP SSL (port 465) and STARTTLS (port 587).
"""
from __future__ import annotations
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional

from sqlalchemy.orm import Session
from backend.db.credentials import load_credentials

logger = logging.getLogger(__name__)

# Map known IMAP hosts -> SMTP hosts
IMAP_TO_SMTP = {
    "imap.gmail.com": ("smtp.gmail.com", 587),
    "imap.outlook.com": ("smtp-mail.outlook.com", 587),
    "imap.mail.yahoo.com": ("smtp.mail.yahoo.com", 587),
    "imap.mail.me.com": ("smtp.mail.me.com", 587),
}


def get_smtp_config(imap_host: str) -> tuple[str, int]:
    """Derive SMTP host/port from IMAP host."""
    return IMAP_TO_SMTP.get(imap_host, ("smtp." + imap_host.replace("imap.", ""), 587))


def send_email(
    db: Session,
    to: str,
    subject: str,
    body: str,
    reply_to_message_id: Optional[str] = None,
) -> dict:
    """
    Send an email using stored SMTP credentials.
    Returns {"success": bool, "error": str|None}
    """
    creds = load_credentials(db)
    if not creds:
        return {"success": False, "error": "No credentials configured. Please set up your account first."}

    imap_host = creds.get("host", "imap.gmail.com")
    smtp_host, smtp_port = get_smtp_config(imap_host)
    sender_email = creds["email"]
    password = creds["password"]

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = sender_email
        msg["To"] = to
        if reply_to_message_id:
            msg["In-Reply-To"] = reply_to_message_id
            msg["References"] = reply_to_message_id

        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.login(sender_email, password)
            server.sendmail(sender_email, [to], msg.as_string())

        logger.info("Email sent from %s to %s (subject: %s)", sender_email[:4] + "****", to, subject)
        return {"success": True, "error": None}

    except smtplib.SMTPAuthenticationError:
        return {"success": False, "error": "Authentication failed. Check your App Password."}
    except smtplib.SMTPException as e:
        logger.error("SMTP error: %s", e)
        return {"success": False, "error": f"SMTP error: {str(e)}"}
    except Exception as e:
        logger.error("Send email failed: %s", e)
        return {"success": False, "error": str(e)}

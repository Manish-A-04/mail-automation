"""
backend/db/crud.py — Typed CRUD helpers for all ORM models.
All queries are parameterized (no raw string interpolation).
"""
from __future__ import annotations
import json
import logging
from datetime import datetime, date
from typing import Optional, List, Dict, Any

from sqlalchemy.orm import Session
from sqlalchemy import select, and_, or_, desc, func

from backend.db.models import Email, EmailThread, EmailSummary, AppConfig

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# AppConfig helpers
# ─────────────────────────────────────────────

def get_config(db: Session, key: str) -> Optional[str]:
    row = db.get(AppConfig, key)
    return row.value if row else None


def set_config(db: Session, key: str, value: str) -> None:
    row = db.get(AppConfig, key)
    if row:
        row.value = value
        row.updated_at = datetime.utcnow()
    else:
        row = AppConfig(key=key, value=value)
        db.add(row)
    db.commit()


def is_setup_complete(db: Session) -> bool:
    val = get_config(db, "setup_complete")
    return val == "true"


# ─────────────────────────────────────────────
# Email helpers
# ─────────────────────────────────────────────

def get_email_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Email)) or 0


def get_last_synced(db: Session) -> Optional[datetime]:
    return db.scalar(select(func.max(Email.timestamp)))


def get_max_uid(db: Session) -> Optional[int]:
    return db.scalar(select(func.max(Email.uid)))


def email_exists(db: Session, message_id: str) -> bool:
    return db.scalar(select(func.count()).where(Email.message_id == message_id)) > 0


def bulk_insert_emails(db: Session, emails: List[Dict[str, Any]]) -> int:
    """Insert emails, skip duplicates by message_id. Returns inserted count."""
    inserted = 0
    for e in emails:
        if email_exists(db, e["message_id"]):
            continue
        obj = Email(
            message_id=e["message_id"],
            uid=e.get("uid"),
            sender=e["sender"],
            sender_name=e.get("sender_name", ""),
            recipients=json.dumps(e.get("recipients", [])),
            subject=e.get("subject", ""),
            body=e.get("body", ""),
            timestamp=e["timestamp"],
            thread_id=e.get("thread_id"),
            folder=e.get("folder", "INBOX"),
            is_read=e.get("is_read", False),
            has_attachments=e.get("has_attachments", False),
            priority=e.get("priority", 0),
            indexed_at=datetime.utcnow(),
        )
        db.add(obj)
        inserted += 1
    db.commit()
    logger.info("Inserted %d new emails", inserted)
    return inserted


def upsert_thread(db: Session, thread_id: str, subject: str, participants: List[str], timestamp: datetime) -> None:
    row = db.get(EmailThread, thread_id)
    if row:
        row.message_count += 1
        if timestamp > row.last_message_at:
            row.last_message_at = timestamp
        existing = set(json.loads(row.participants))
        existing.update(participants)
        row.participants = json.dumps(list(existing))
    else:
        row = EmailThread(
            thread_id=thread_id,
            subject=subject,
            participants=json.dumps(participants),
            last_message_at=timestamp,
            message_count=1,
        )
        db.add(row)
    db.commit()


def insert_summary(db: Session, email_id: int, summary_text: str) -> None:
    existing = db.scalar(select(EmailSummary).where(EmailSummary.email_id == email_id))
    if existing:
        existing.summary_text = summary_text
        existing.generated_at = datetime.utcnow()
    else:
        db.add(EmailSummary(email_id=email_id, summary_text=summary_text))
    db.commit()


# ─────────────────────────────────────────────
# Structured retrieval (Tier 0)
# ─────────────────────────────────────────────

def get_emails_filtered(
    db: Session,
    sender: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    folder: Optional[str] = None,
    is_read: Optional[bool] = None,
    has_attachments: Optional[bool] = None,
    min_priority: Optional[int] = None,
    limit: int = 20,
    offset: int = 0,
    exclude_last_n: Optional[int] = None,
    order_desc: bool = True,
) -> List[Email]:
    """
    Pure SQL retrieval with optional filters.
    exclude_last_n: skip the N most recent emails (for 'all except last N' queries).
    """
    conditions = []
    if sender:
        conditions.append(Email.sender.ilike(f"%{sender}%"))
    if date_from:
        if isinstance(date_from, datetime):
            conditions.append(Email.timestamp >= date_from)
        else:
            conditions.append(Email.timestamp >= datetime(date_from.year, date_from.month, date_from.day))
    if date_to:
        if isinstance(date_to, datetime):
            conditions.append(Email.timestamp <= date_to)
        else:
            end = datetime(date_to.year, date_to.month, date_to.day, 23, 59, 59)
            conditions.append(Email.timestamp <= end)
    if folder:
        conditions.append(Email.folder == folder)
    if is_read is not None:
        conditions.append(Email.is_read == is_read)
    if has_attachments is not None:
        conditions.append(Email.has_attachments == has_attachments)
    if min_priority is not None:
        conditions.append(Email.priority >= min_priority)

    q = select(Email)
    if conditions:
        q = q.where(and_(*conditions))
    q = q.order_by(desc(Email.timestamp) if order_desc else Email.timestamp)
    q = q.limit(limit).offset(offset)

    emails = list(db.scalars(q).all())

    if exclude_last_n and exclude_last_n > 0:
        emails = emails[exclude_last_n:]

    return emails


def get_emails_by_ids(db: Session, ids: List[int]) -> List[Email]:
    if not ids:
        return []
    return list(db.scalars(select(Email).where(Email.id.in_(ids))).all())


def get_email_by_id(db: Session, email_id: int) -> Optional[Email]:
    return db.get(Email, email_id)


def get_thread_emails(db: Session, thread_id: str) -> List[Email]:
    return list(
        db.scalars(
            select(Email)
            .where(Email.thread_id == thread_id)
            .order_by(Email.timestamp)
        ).all()
    )


def get_all_threads(db: Session, limit: int = 50) -> List[EmailThread]:
    return list(
        db.scalars(
            select(EmailThread)
            .order_by(desc(EmailThread.last_message_at))
            .limit(limit)
        ).all()
    )


def get_all_emails_for_indexing(db: Session) -> List[Email]:
    """Return all emails ordered by id for full re-index."""
    return list(db.scalars(select(Email).order_by(Email.id)).all())


def get_emails_without_summary(db: Session) -> List[Email]:
    stmt = (
        select(Email)
        .outerjoin(EmailSummary, Email.id == EmailSummary.email_id)
        .where(EmailSummary.email_id == None)  # noqa: E711
    )
    return list(db.scalars(stmt).all())

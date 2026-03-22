"""
backend/api/routes/emails.py — Standard REST endpoints for emails, threads, search, and send.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date
from pydantic import BaseModel

from backend.db.init_db import get_db
from backend.db.crud import (
    get_emails_filtered, get_email_by_id, get_thread_emails,
    get_all_threads, get_email_count
)
from backend.db.models import Email
from backend.indexing.smtp_sender import send_email
from backend.indexing.bm25_indexer import bm25_index

router = APIRouter()


# ─── Models ───────────────────────────────────────────────


class SendEmailRequest(BaseModel):
    to: str
    subject: str
    body: str
    reply_to_message_id: Optional[str] = None


# ─── Helpers ──────────────────────────────────────────────


def _serialize_email(e: Email, include_body: bool = False) -> dict:
    result = {
        "id": e.id,
        "sender": e.sender,
        "sender_name": e.sender_name,
        "subject": e.subject,
        "timestamp": e.timestamp.isoformat() if e.timestamp else None,
        "is_read": e.is_read,
        "has_attachments": e.has_attachments,
        "thread_id": e.thread_id,
        "snippet": ((e.body or "")[:120] + "...") if e.body and len(e.body) > 120 else (e.body or ""),
    }
    if include_body:
        result["body"] = e.body
        result["recipients"] = e.recipients
        result["message_id"] = e.message_id
        result["summary"] = e.summary.summary_text if e.summary else None
    return result


# ─── Endpoints ────────────────────────────────────────────


@router.get("/")
def list_emails(
    sender: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = 40,
    offset: int = 0,
    db: Session = Depends(get_db)
):
    """Returns a paginated list of emails with optional filters."""
    emails = get_emails_filtered(
        db, sender=sender, date_from=date_from, date_to=date_to, limit=limit, offset=offset
    )
    return [_serialize_email(e) for e in emails]


@router.get("/search")
def search_emails(
    q: str = Query(..., min_length=1, description="Search query"),
    limit: int = 20,
    db: Session = Depends(get_db)
):
    """
    Fast BM25 keyword search over indexed emails.
    Falls back to SQL ILIKE search if BM25 index not ready.
    """
    if bm25_index.is_ready:
        results = bm25_index.search(q, top_k=limit)
        email_ids = [eid for eid, score in results]
        if email_ids:
            from backend.db.crud import get_emails_by_ids
            emails = get_emails_by_ids(db, email_ids)
            return [_serialize_email(e) for e in emails]

    # SQL fallback — search in subject and sender
    from sqlalchemy import select, or_
    from backend.db.models import Email as EmailModel
    stmt = (
        select(EmailModel)
        .where(or_(
            EmailModel.subject.ilike(f"%{q}%"),
            EmailModel.sender.ilike(f"%{q}%"),
            EmailModel.sender_name.ilike(f"%{q}%"),
        ))
        .order_by(EmailModel.timestamp.desc())
        .limit(limit)
    )
    emails = list(db.scalars(stmt).all())
    return [_serialize_email(e) for e in emails]


@router.get("/threads")
def list_threads(limit: int = 50, db: Session = Depends(get_db)):
    """List recent threads."""
    threads = get_all_threads(db, limit)
    return [{
        "thread_id": t.thread_id,
        "subject": t.subject,
        "message_count": t.message_count,
        "last_message_at": t.last_message_at.isoformat() if t.last_message_at else None,
    } for t in threads]


@router.get("/thread/{thread_id}")
def get_thread(thread_id: str, db: Session = Depends(get_db)):
    """Get all emails in a specific thread."""
    emails = get_thread_emails(db, thread_id)
    if not emails:
        raise HTTPException(status_code=404, detail="Thread not found")
    return [_serialize_email(e, include_body=True) for e in emails]


@router.get("/count")
def email_count(db: Session = Depends(get_db)):
    """Return total email count."""
    return {"count": get_email_count(db)}


@router.post("/send")
def send_mail(req: SendEmailRequest, db: Session = Depends(get_db)):
    """Send an email using stored SMTP credentials."""
    result = send_email(
        db,
        to=req.to,
        subject=req.subject,
        body=req.body,
        reply_to_message_id=req.reply_to_message_id,
    )
    if not result["success"]:
        raise HTTPException(status_code=500, detail=result["error"])
    return {"sent": True}


@router.patch("/{email_id}/read")
def mark_read(email_id: int, db: Session = Depends(get_db)):
    """Mark an email as read."""
    e = get_email_by_id(db, email_id)
    if not e:
        raise HTTPException(status_code=404, detail="Email not found")
    e.is_read = True
    db.commit()
    return {"id": email_id, "is_read": True}


@router.get("/{email_id}")
def get_email(email_id: int, db: Session = Depends(get_db)):
    """Get full details of a single email."""
    e = get_email_by_id(db, email_id)
    if not e:
        raise HTTPException(status_code=404, detail="Email not found")
    return _serialize_email(e, include_body=True)

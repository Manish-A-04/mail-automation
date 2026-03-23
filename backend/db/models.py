"""
backend/db/models.py — SQLAlchemy ORM models.
"""
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, ForeignKey, Index
)
from sqlalchemy.orm import DeclarativeBase, relationship
from datetime import datetime


class Base(DeclarativeBase):
    pass


class EmailThread(Base):
    __tablename__ = "email_threads"

    thread_id = Column(String, primary_key=True)
    subject = Column(Text, default="")
    participants = Column(Text, default="[]")   # JSON list of addresses
    last_message_at = Column(DateTime, nullable=True)
    message_count = Column(Integer, default=1)

    emails = relationship("Email", back_populates="thread_obj", lazy="select")


class Email(Base):
    __tablename__ = "emails"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(String, unique=True, nullable=False)
    uid = Column(Integer, nullable=True)          # IMAP UID for incremental sync
    sender = Column(String, nullable=False)
    sender_name = Column(String, default="")
    recipients = Column(Text, default="[]")       # JSON list
    subject = Column(Text, default="")
    body = Column(Text, default="")
    timestamp = Column(DateTime, nullable=False, default=datetime.utcnow)
    thread_id = Column(String, ForeignKey("email_threads.thread_id"), nullable=True)
    folder = Column(String, default="INBOX")
    is_read = Column(Boolean, default=False)
    has_attachments = Column(Boolean, default=False)
    priority = Column(Integer, default=0)
    indexed_at = Column(DateTime, nullable=True)

    thread_obj = relationship("EmailThread", back_populates="emails")
    summary = relationship("EmailSummary", back_populates="email", uselist=False, lazy="select")

    __table_args__ = (
        Index("idx_emails_sender", "sender"),
        Index("idx_emails_timestamp", "timestamp"),
        Index("idx_emails_thread_id", "thread_id"),
        Index("idx_emails_uid", "uid"),
        Index("idx_emails_priority", "priority"),
    )


class EmailSummary(Base):
    __tablename__ = "email_summaries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email_id = Column(Integer, ForeignKey("emails.id"), nullable=False, unique=True)
    summary_text = Column(Text, default="")
    generated_at = Column(DateTime, default=datetime.utcnow)

    email = relationship("Email", back_populates="summary")


class AppConfig(Base):
    """Key-value store for app settings and encrypted credentials."""
    __tablename__ = "app_config"

    key = Column(String, primary_key=True)
    value = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

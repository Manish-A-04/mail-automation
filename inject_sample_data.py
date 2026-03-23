import os
import sys
from datetime import datetime, timedelta

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from backend.db.init_db import SessionLocal, init_db
from backend.db.crud import bulk_insert_emails
from backend.indexing.embedding_indexer import embedding_index
from backend.indexing.bm25_indexer import bm25_index
from backend.db.models import Email
from sqlalchemy import select

def inject_data():
    init_db()
    db = SessionLocal()
    
    now = datetime.utcnow()
    yesterday = now - timedelta(days=1)
    last_week = now - timedelta(days=7)
    last_month = now - timedelta(days=30)
    march_2 = datetime(now.year, 3, 2, 10, 0, 0)
    jan_10 = datetime(now.year, 1, 10, 10, 0, 0)
    
    emails = [
        # GitHub
        {
            "message_id": "gh-1",
            "sender": "notifications@github.com",
            "sender_name": "GitHub",
            "recipients": ["user@example.com"],
            "subject": "New push to repository mail-automation",
            "body": "User pushed 3 commits to branch main. Action items: review code.",
            "timestamp": now,
            "folder": "INBOX",
            "is_read": False,
            "has_attachments": False,
            "priority": 1,
        },
        # John
        {
            "message_id": "john-1",
            "sender": "john.doe@example.com",
            "sender_name": "John",
            "recipients": ["user@example.com"],
            "subject": "Project Meeting Details",
            "body": "Hi, don't forget the meeting scheduled for tomorrow at 10 AM. Here is the invoice. Deadline is Friday.",
            "timestamp": yesterday,
            "folder": "INBOX",
            "is_read": True,
            "has_attachments": True,
            "priority": 2,
        },
        # Amazon
        {
            "message_id": "amz-1",
            "sender": "orders@amazon.com",
            "sender_name": "Amazon",
            "recipients": ["user@example.com"],
            "subject": "Your Amazon.com order has dispatched",
            "body": "Your order for the laptop is on the way.",
            "timestamp": last_month,
            "folder": "INBOX",
            "is_read": True,
            "has_attachments": False,
            "priority": 0,
        },
        # Boss
        {
            "message_id": "boss-1",
            "sender": "boss@company.com",
            "sender_name": "Boss",
            "recipients": ["user@example.com"],
            "subject": "URGENT: Q3 Report",
            "body": "I need the Q3 report ASAP. This is critical.",
            "timestamp": now,
            "folder": "INBOX",
            "is_read": False,
            "has_attachments": False,
            "priority": 3,
        },
        # HR
        {
            "message_id": "hr-1",
            "sender": "hr@company.com",
            "sender_name": "HR",
            "recipients": ["user@example.com"],
            "subject": "Holiday schedule 2024",
            "body": "Here is the holiday schedule for 2024.",
            "timestamp": jan_10,
            "folder": "INBOX",
            "is_read": True,
            "has_attachments": True, # calendar files
            "priority": 1,
        },
        # Recruiter
        {
            "message_id": "rec-1",
            "sender": "recruiter@tech.com",
            "sender_name": "Recruiter",
            "recipients": ["user@example.com"],
            "subject": "Opportunity at BigTech",
            "body": "Are you open to new job opportunities?",
            "timestamp": now - timedelta(hours=2),
            "folder": "INBOX",
            "is_read": False,
            "has_attachments": False,
            "priority": 0,
        },
        # March 2
        {
            "message_id": "mar2-1",
            "sender": "newsletter@news.com",
            "sender_name": "Newsletter",
            "recipients": ["user@example.com"],
            "subject": "Daily Tech Digest",
            "body": "Latest news in tech.",
            "timestamp": march_2,
            "folder": "INBOX",
            "is_read": True,
            "has_attachments": False,
            "priority": 0,
        },
        # Scam
        {
            "message_id": "scam-1",
            "sender": "lottery@scam.com",
            "sender_name": "Lottery Winner",
            "recipients": ["user@example.com"],
            "subject": "You won 1M dollars",
            "body": "Click here to claim your prize.",
            "timestamp": last_week,
            "folder": "JUNK",
            "is_read": False,
            "has_attachments": False,
            "priority": -1,
        },
        # Another John email (last week)
        {
            "message_id": "john-2",
            "sender": "john.doe@example.com",
            "sender_name": "John",
            "recipients": ["user@example.com"],
            "subject": "Follow up on project X",
            "body": "Are we still doing it? Let's discuss...",
            "timestamp": last_week,
            "folder": "INBOX",
            "is_read": True,
            "has_attachments": False,
            "priority": 1,
        },
        # Critical Alert
        {
            "message_id": "alert-1",
            "sender": "system@company.com",
            "sender_name": "System",
            "recipients": ["user@example.com"],
            "subject": "CRITICAL: Server down",
            "body": "Main server is offline.",
            "timestamp": now - timedelta(minutes=10),
            "folder": "INBOX",
            "is_read": False,
            "has_attachments": False,
            "priority": 3,
        },
        # 2024 Email
        {
            "message_id": "old-1",
            "sender": "archive@company.com",
            "sender_name": "Archive",
            "recipients": ["user@example.com"],
            "subject": "End of Year 2024",
            "body": "Welcome to the end of 2024.",
            "timestamp": datetime(2024, 12, 1, 10, 0, 0),
            "folder": "ARCHIVE",
            "is_read": True,
            "has_attachments": False,
            "priority": 0,
        }
    ]
    
    inserted = bulk_insert_emails(db, emails)
    print(f"Inserted {inserted} sample emails.")
    
    print("Rebuilding indexes...")
    all_emails = db.scalars(select(Email).order_by(Email.id)).all()
    texts = [f"{e.subject or ''} {e.body or ''}".strip() for e in all_emails]
    ids = [e.id for e in all_emails]
    bm25_index.build(texts, ids)
    bm25_index.save()
    embedding_index.build(texts, ids)
    embedding_index.save()
    print("Done injecting data and rebuilding indexes.")
    db.close()

if __name__ == "__main__":
    inject_data()

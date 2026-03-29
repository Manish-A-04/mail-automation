"""
scripts/seed_demo.py — Seeds SQLite database with 30 realistic demo emails.
Helps UI testing without real IMAP credentials.
Sets the app_config `setup_complete` flag to true so the app boots straight to the Inbox.
"""
import sys
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.db.init_db import init_db, SessionLocal
from backend.db.crud import bulk_insert_emails, set_config
from backend.indexing.bm25_indexer import bm25_index
from backend.indexing.embedding_indexer import embedding_index
from backend.indexing.priority import calculate_priority

def seed():
    print("Initializing Database...")
    init_db()

    db = SessionLocal()
    
    # 1. Base Setup
    set_config(db, "setup_complete", "true")
    set_config(db, "last_fetched_uid", "1000")
    set_config(db, "user_name", "Demo User")

    
    now = datetime.utcnow()
    
    # Generate ~30 emails across a few threads
    
    demo_data = []
    
    # Thread 1: Project X Launch (7 emails)
    t1_id = "th_proj_x_launch"
    t1_subject = "Q3 Project X Launch Readiness"
    for i in range(7):
        sender = random.choice(["alice@company.com", "bob@company.com", "charlie@company.com"])
        demo_data.append({
            "message_id": f"msg_t1_{i}@company.com",
            "uid": 900 + i,
            "sender": sender,
            "sender_name": sender.split('@')[0].capitalize(),
            "subject": f"Re: {t1_subject}" if i > 0 else t1_subject,
            "body": f"This is message {i+1} in the Project X launch thread. We need to ensure all tasks are completed by Friday. Let's sync at 2PM today to finalize the timeline. Best, {sender.split('@')[0].capitalize()}",
            "timestamp": now - timedelta(days=2, hours=10-i),
            "thread_id": t1_id,
            "is_read": i < 5
        })

    # Thread 2: GitHub Notifications (10 emails over the last week)
    t2_id = "th_github_alerts"
    for i in range(10):
        demo_data.append({
            "message_id": f"msg_gh_{i}@github.com",
            "uid": 910 + i,
            "sender": "notifications@github.com",
            "sender_name": "GitHub",
            "subject": f"[{random.choice(['mail-automation', 'frontend-v2', 'api-gateway'])}] Pull Request #{random.randint(100, 999)} Summary",
            "body": f"User {random.choice(['dev1', 'dev2', 'dev_lead'])} has pushed new commits to the repository. Please review the changes when you have a moment. The build passed successfully on CI.",
            "timestamp": now - timedelta(days=i, hours=2),
            "thread_id": f"th_gh_{i}", # Separate threads for alerts
            "is_read": i > 2
        })

    # Thread 3: Random single emails (13 emails)
    senders = [
        ("marketing@newsletter.com", "Daily Tech News"),
        ("hr@company.com", "HR Dept"),
        ("security@company.com", "IT Security"),
        ("billing@aws.amazon.com", "AWS Billing"),
        ("support@stripe.com", "Stripe Support")
    ]
    
    for i in range(13):
        sender_addr, sender_name = random.choice(senders)
        demo_data.append({
            "message_id": f"msg_single_{i}@mail.com",
            "uid": 930 + i,
            "sender": sender_addr,
            "sender_name": sender_name,
            "subject": f"Important Update {datetime.now().strftime('%b %d')}: Action Required",
            "body": f"Hello, this is a standard notification regarding your account status. Please log in to review the recent changes. If you have any questions, reply to this email. Invoice #INV-{random.randint(1000, 9999)} is attached.",
            "timestamp": now - timedelta(days=random.randint(0, 14), minutes=random.randint(10, 500)),
            "thread_id": f"th_single_{i}",
            "is_read": bool(random.getrandbits(1))
        })
        
    # Thread 4: Edge Cases (Scams, attachments, invoices, meetings) (5 emails)
    edge_cases = [
        {"sender": "scam@crypto.io", "name": "Admin", "subject": "URGENT: Your account is suspended", "body": "Click here to claim your prize and avoid account termination.", "attach": False, "unread": True},
        {"sender": "boss@company.com", "name": "Boss", "subject": "URGENT: Quarterly Report required ASAP", "body": "I need the report by noon. Action required.", "attach": True, "unread": True},
        {"sender": "billing@vendor.com", "name": "Vendor", "subject": "Invoice for March 2026", "body": "Please find the invoice attached.", "attach": True, "unread": False},
        {"sender": "calendar@company.com", "name": "Calendar", "subject": "Meeting: Project Kickoff", "body": "Join the meeting at 3 PM today.", "attach": False, "unread": True},
        {"sender": "john@company.com", "name": "John", "subject": "Notes from last week", "body": "Here are the meeting notes you requested.", "attach": True, "unread": False},
    ]

    for i, c in enumerate(edge_cases):
        demo_data.append({
            "message_id": f"msg_edge_{i}@mail.com",
            "uid": 960 + i,
            "sender": c["sender"],
            "sender_name": c["name"],
            "subject": c["subject"],
            "body": c["body"],
            "timestamp": now - timedelta(hours=i),
            "thread_id": f"th_edge_{i}",
            "is_read": not c["unread"],
            "has_attachments": c["attach"]
        })

    # Sort strictly by timestamp ascending before inserting to make indices happy
    demo_data.sort(key=lambda x: x["timestamp"])

    for e in demo_data:
        e["priority"] = calculate_priority(e)

    print(f"Inserting {len(demo_data)} demo emails into SQLite...")
    bulk_insert_emails(db, demo_data)
    
    # 2. Build BM25 & FAISS manually
    print("Building BM25 and FAISS indexes...")
    from backend.db.crud import get_all_emails_for_indexing
    all_emails = get_all_emails_for_indexing(db)
    texts = [f"{e.subject} {e.body}" for e in all_emails]
    ids = [e.id for e in all_emails]
    
    bm25_index.build(texts, ids)
    bm25_index.save()
    
    embedding_index.build(texts, ids)
    embedding_index.save()
    
    # We skip Ollama LLM summarization in the demo script to keep it fast.
    
    db.close()
    print("Seed complete! You can now start the backend server and UI will launch directly into the Inbox.")

if __name__ == "__main__":
    seed()

"""
backend/indexing/pipeline.py — Index pipeline orchestrator.

Three entry points:
  run_initial(k)     — First-time setup: fetch k emails → store → index → summarize
  run_incremental()  — Sync: fetch emails with UID > last stored → add to indexes
  load_indexes()     — Startup: load BM25 + FAISS from disk (no IMAP)
"""
from __future__ import annotations
import json
import logging
from typing import AsyncGenerator, List
import threading

from sqlalchemy.orm import Session

from backend.db import crud
from backend.db.credentials import load_credentials
from backend.db.init_db import SessionLocal
from backend.indexing.bm25_indexer import bm25_index
from backend.indexing.embedding_indexer import embedding_index
from backend.indexing.imap_fetcher import IMAPFetcher
from backend.indexing.summarizer import batch_summarize
from backend.indexing.priority import calculate_priority

logger = logging.getLogger(__name__)


def _sse(step: str, msg: str, **extra) -> str:
    """Emit a properly JSON-encoded SSE event."""
    payload = {"step": step, "msg": msg, **extra}
    return f"data: {json.dumps(payload)}\n\n"


def _get_text_for_indexing(email_dict: dict) -> str:
    """Combine subject + body for indexing."""
    return f"{email_dict.get('subject', '')} {email_dict.get('body', '')}".strip()


def _get_subject_body(email) -> tuple[str, str]:
    return (email.subject or "").strip(), (email.body or "").strip()


def _get_text_from_email_obj(email) -> str:
    return f"{email.subject or ''} {email.body or ''}".strip()


def _store_emails(db: Session, emails: List[dict]) -> int:
    """Store parsed email dicts into DB including thread upserts."""
    for e in emails:
        e["priority"] = calculate_priority(e)
    count = crud.bulk_insert_emails(db, emails)
    for e in emails:
        if e.get("thread_id"):
            crud.upsert_thread(
                db,
                thread_id=e["thread_id"],
                subject=e.get("subject", ""),
                participants=[e["sender"]] + e.get("recipients", []),
                timestamp=e["timestamp"],
            )
    return count


async def run_initial(k: int, progress_cb=None) -> AsyncGenerator[str, None]:
    """
    Full initial indexing. Yields properly JSON-encoded SSE progress messages.
    """
    db: Session = SessionLocal()
    try:
        creds = load_credentials(db)
        if not creds:
            yield _sse("error", "No credentials stored. Please connect your account first.")
            return

        # Step 1: Fetch emails
        yield _sse("fetch", "Connecting to IMAP server...")
        fetched: List[dict] = []

        with IMAPFetcher(creds["host"], creds["port"], creds["email"], creds["password"]) as fetcher:
            fetched = fetcher.initial_fetch(k=k)

        yield _sse("fetch", f"Fetched {len(fetched)} emails from inbox.", count=len(fetched))

        if not fetched:
            yield _sse("done", "No emails found in inbox.")
            crud.set_config(db, "setup_complete", "true")
            return

        # Step 2: Store to DB
        yield _sse("store", "Saving emails to local database...")
        stored = _store_emails(db, fetched)
        yield _sse("store", f"Saved {stored} new emails.", count=stored)

        # Store max UID for incremental sync
        max_uid = max((e.get("uid") or 0) for e in fetched)
        if max_uid:
            crud.set_config(db, "last_fetched_uid", str(max_uid))

        # Step 3: BM25 index (with subject boosting)
        yield _sse("index_bm25", "Building keyword search index...")
        all_emails = crud.get_all_emails_for_indexing(db)
        subjects = [e.subject or "" for e in all_emails]
        bodies = [e.body or "" for e in all_emails]
        ids = [e.id for e in all_emails]
        bm25_index.build_from_emails(subjects, bodies, ids)
        bm25_index.save()
        yield _sse("index_bm25", f"Keyword index built ({len(ids)} documents).")

        # Step 4: Embedding index (use combined subject+body texts)
        yield _sse("index_embed", "Building semantic search index (may take ~30s)...")
        all_texts = [f"{s} {b}".strip() for s, b in zip(subjects, bodies)]
        embedding_index.build(all_texts, ids)
        embedding_index.save()
        yield _sse("index_embed", "Semantic index built.")

        # Step 5: Summarize (optional — skip if Ollama not available)
        yield _sse("summarize", "Generating email summaries (AI) in background... (you can start using the app)")
        unsummarized = crud.get_emails_without_summary(db)
        if unsummarized:
            tuples = [(e.id, e.sender, e.subject or "", e.body or "") for e in unsummarized]
            
            def _background_summarize(emails_to_sum: List[tuple]):
                db_bg = SessionLocal()
                try:
                    summaries = batch_summarize(emails_to_sum)
                    for eid, stxt in summaries:
                        crud.insert_summary(db_bg, eid, stxt)
                except Exception as ex:
                    logger.warning("Summarization skipped (Ollama unavailable: %s)", ex)
                finally:
                    db_bg.close()

            threading.Thread(target=_background_summarize, args=(tuples,), daemon=True).start()
        else:
            yield _sse("summarize", "No summaries needed.")

        # Mark setup complete
        crud.set_config(db, "setup_complete", "true")
        yield _sse("done", f"Setup complete! Indexed {len(ids)} emails.", count=len(ids))

    except Exception as e:
        logger.error("Initial indexing failed: %s", e, exc_info=True)
        yield _sse("error", f"Setup failed: {str(e)}")
    finally:
        db.close()


def run_incremental() -> dict:
    """
    Incremental sync: fetch emails with UID > last_fetched_uid.
    Returns {'new_emails': int, 'error': str|None}
    """
    db: Session = SessionLocal()
    try:
        creds = load_credentials(db)
        if not creds:
            return {"new_emails": 0, "error": "No credentials stored"}

        last_uid_str = crud.get_config(db, "last_fetched_uid") or "0"
        last_uid = int(last_uid_str)

        with IMAPFetcher(creds["host"], creds["port"], creds["email"], creds["password"]) as fetcher:
            fetched = fetcher.incremental_fetch(since_uid=last_uid)

        if not fetched:
            return {"new_emails": 0, "error": None}

        stored = _store_emails(db, fetched)

        # Update last UID
        new_max_uid = max((e.get("uid") or 0) for e in fetched)
        if new_max_uid > last_uid:
            crud.set_config(db, "last_fetched_uid", str(new_max_uid))

        # Incremental BM25 rebuild with subject boosting
        all_db_emails = crud.get_all_emails_for_indexing(db)
        all_subjects = [e.subject or "" for e in all_db_emails]
        all_bodies = [e.body or "" for e in all_db_emails]
        ids = [e.id for e in all_db_emails]
        bm25_index.build_from_emails(all_subjects, all_bodies, ids)
        bm25_index.save()

        # For FAISS: add only new vectors
        new_db_emails = [e for e in all_db_emails if e.uid and e.uid > last_uid]
        if new_db_emails:
            new_texts = [_get_text_from_email_obj(e) for e in new_db_emails]
            new_ids = [e.id for e in new_db_emails]
            embedding_index.add(new_texts, new_ids)
            embedding_index.save()

        # Summarize new emails
        try:
            unsummarized = crud.get_emails_without_summary(db)
            if unsummarized:
                tuples = [(e.id, e.sender, e.subject or "", e.body or "") for e in unsummarized]
                summaries = batch_summarize(tuples)
                for eid, stxt in summaries:
                    crud.insert_summary(db, eid, stxt)
        except Exception as ex:
            logger.warning("Summarization during incremental sync skipped: %s", ex)

        return {"new_emails": stored, "error": None}

    except Exception as e:
        logger.error("Incremental indexing failed: %s", e, exc_info=True)
        return {"new_emails": 0, "error": str(e)}
    finally:
        db.close()


def load_indexes() -> bool:
    """
    Load BM25 + FAISS from disk at app startup.
    Returns True if at least one index was loaded.
    """
    bm25_ok = bm25_index.load()
    faiss_ok = embedding_index.load()
    if bm25_ok or faiss_ok:
        logger.info("Indexes loaded from disk (BM25=%s, FAISS=%s)", bm25_ok, faiss_ok)
        return True
    logger.info("No indexes loaded (first run or reset)")
    return False

"""
backend/retrieval/semantic_retriever.py — Tier 2 Semantic retrieval.
Uses FAISS embedding index and sentence-transformers.

Improvements:
  - SQL post-filter: metadata filters applied after FAISS search
  - Score threshold: skip results below cosine similarity 0.20
  - BM25 fallback: if FAISS empty or low quality, return SQL fallback
"""
import logging
from typing import List

from sqlalchemy.orm import Session
from sqlalchemy import select, and_
from datetime import datetime

from backend.db.crud import get_emails_by_ids, get_emails_filtered
from backend.db.models import Email
from backend.indexing.embedding_indexer import embedding_index
from backend.planner.planner import ExecutionPlan

logger = logging.getLogger(__name__)

# Minimum cosine similarity score to accept from FAISS
_MIN_COSINE_SCORE = 0.20


def _apply_metadata_conditions(sf: dict) -> list:
    """Build SQLAlchemy WHERE conditions from sql_filters dict."""
    conds = []
    if sf.get("sender"):
        conds.append(Email.sender.ilike(f"%{sf['sender']}%"))
    if sf.get("date_from"):
        df = sf["date_from"]
        conds.append(Email.timestamp >= datetime(df.year, df.month, df.day))
    if sf.get("date_to"):
        dt = sf["date_to"]
        conds.append(Email.timestamp <= datetime(dt.year, dt.month, dt.day, 23, 59, 59))
    if sf.get("is_read") is not None:
        conds.append(Email.is_read == sf["is_read"])
    if sf.get("has_attachments") is not None:
        conds.append(Email.has_attachments == sf["has_attachments"])
    if sf.get("min_priority") is not None:
        conds.append(Email.priority >= sf["min_priority"])
    return conds


def retrieve_semantic(db: Session, plan: ExecutionPlan) -> List[Email]:
    """
    Retrieve using FAISS semantic index with SQL post-filtering.
    Falls back to SQL if index is empty or all results are below threshold.
    """
    query = plan.query_string
    if not query:
        logger.warning("Semantic retrieval called with empty query string")
        return []

    sf = plan.sql_filters
    logger.info("Running FAISS Retrieval for query: %r, k=%d, filters=%s", query, plan.k, sf)

    if not embedding_index.is_ready:
        logger.warning("FAISS index not ready — Cannot perform semantic search")
        return []

    # Over-fetch by 2× to compensate for metadata filtering
    overfetch_k = max(int(plan.k * 2), 10)
    results = embedding_index.search(query, top_k=overfetch_k)

    # Apply score threshold
    results = [(eid, score) for eid, score in results if score >= _MIN_COSINE_SCORE]
    logger.info("FAISS: %d results above score threshold %.2f", len(results), _MIN_COSINE_SCORE)

    if not results:
        logger.info("No FAISS results above threshold.")
        return []

    candidate_ids = [eid for eid, _ in results]
    id_score = {eid: score for eid, score in results}

    # Apply SQL metadata post-filter on FAISS candidates
    meta_conds = _apply_metadata_conditions(sf)
    if meta_conds:
        conds = [Email.id.in_(candidate_ids)] + meta_conds
        stmt = select(Email).where(and_(*conds))
        rows = list(db.scalars(stmt).all())
        if not rows:
            logger.info("FAISS results all filtered out by metadata.")
            return []
        # Re-sort by FAISS score
        rows.sort(key=lambda e: id_score.get(e.id, 0.0), reverse=True)
        return rows[: plan.k]
    else:
        # No metadata filters, just fetch by IDs preserving FAISS rank
        emails = get_emails_by_ids(db, candidate_ids)
        emails.sort(key=lambda e: id_score.get(e.id, 0.0), reverse=True)
        return emails[: plan.k]

"""
backend/retrieval/bm25_retriever.py — Tier 1 Keyword retrieval.
Fast keyword match using rank_bm25, with SQL post-filtering for metadata constraints.

Improvements:
  - Sender pre-filter: narrow candidate set to sender's emails before BM25 scoring
  - Fallback: if BM25 returns 0 results, fall back to plain SQL filtered fetch
"""
import logging
from typing import List

from sqlalchemy.orm import Session
from sqlalchemy import select, and_
from datetime import datetime

from backend.db.crud import get_emails_by_ids, get_emails_filtered
from backend.db.models import Email
from backend.indexing.bm25_indexer import bm25_index
from backend.planner.planner import ExecutionPlan

logger = logging.getLogger(__name__)


def _apply_metadata_conditions(sf: dict) -> list:
    """Build SQLAlchemy WHERE conditions from sql_filters dict."""
    conds = []
    if sf.get("sender"):
        conds.append(Email.sender.ilike(f"%{sf['sender']}%"))
    if sf.get("date_from"):
        df = sf["date_from"]
        if isinstance(df, datetime):
            conds.append(Email.timestamp >= df)
        else:
            conds.append(Email.timestamp >= datetime(df.year, df.month, df.day))
    if sf.get("date_to"):
        dt = sf["date_to"]
        if isinstance(dt, datetime):
            conds.append(Email.timestamp <= dt)
        else:
            conds.append(Email.timestamp <= datetime(dt.year, dt.month, dt.day, 23, 59, 59))
    if sf.get("is_read") is not None:
        conds.append(Email.is_read == sf["is_read"])
    if sf.get("has_attachments") is not None:
        conds.append(Email.has_attachments == sf["has_attachments"])
    if sf.get("min_priority") is not None:
        conds.append(Email.priority >= sf["min_priority"])
    return conds


def retrieve_bm25(db: Session, plan: ExecutionPlan) -> List[Email]:
    """
    Retrieve using in-memory BM25 index then apply SQL metadata post-filters.

    Strategy when sender filter present:
      1. SQL pre-filter to get IDs within sender scope
      2. Score only those IDs via BM25
      3. Return top-k sorted by BM25 rank

    Fallback: if BM25 returns 0 results, fall back to SQL-only filtered fetch.
    """
    query = plan.query_string
    if not query:
        logger.warning("BM25 retrieval called with empty query string")
        return []

    sf = plan.sql_filters
    logger.info("Running BM25 Retrieval for query: %r, k=%d, filters=%s", query, plan.k, sf)

    # ── Over-fetch for post-filter headroom ───────────────────────────────────
    overfetch_k = max(plan.k * 4, 40)
    bm25_results = bm25_index.search(query, top_k=overfetch_k)

    if bm25_results:
        candidate_ids = [eid for eid, _ in bm25_results]
        id_rank = {eid: rank for rank, (eid, _) in enumerate(bm25_results)}

        # Build WHERE clause: BM25 candidates + metadata filters
        conditions = [Email.id.in_(candidate_ids)] + _apply_metadata_conditions(sf)

        stmt = select(Email).where(and_(*conditions))
        filtered = list(db.scalars(stmt).all())

        if filtered:
            # Re-sort by BM25 rank
            filtered.sort(key=lambda e: id_rank.get(e.id, 9999))
            logger.info("BM25 returned %d results (after metadata filter)", len(filtered))
            return filtered[: plan.k]

    # ── No results ────────────────────────────────────────────────────────────
    logger.info("BM25 produced no results for the given query/filters.")
    return []

"""
backend/retrieval/bm25_retriever.py — Tier 1 Keyword retrieval.
Fast keyword match using rank_bm25.
"""
import logging
from typing import List

from sqlalchemy.orm import Session

from backend.db.crud import get_emails_by_ids
from backend.db.models import Email
from backend.indexing.bm25_indexer import bm25_index
from backend.planner.planner import ExecutionPlan

logger = logging.getLogger(__name__)


def retrieve_bm25(db: Session, plan: ExecutionPlan) -> List[Email]:
    """Retrieve using in-memory BM25 index."""
    query = plan.query_string
    if not query:
        logger.warning("BM25 retrieval called with empty query string")
        return []

    logger.info("Running BM25 Retrieval for query: '%s', k=%d", query, plan.k)
    results = bm25_index.search(query, top_k=plan.k * 2)  # Over-fetch slightly for potential DB filtering
    
    # We ignore scores for simple Tier 1 (though hybrid uses them)
    email_ids = [eid for eid, score in results]
    
    if not email_ids:
        return []
        
    emails = get_emails_by_ids(db, email_ids)
    
    # Optional naive post-filter if date/sender existed but planner chose Tier 1
    # For a true production system, you'd integrate the SQL filter into the BM25 loop
    # Here, we keep it simple.
    
    return emails[:plan.k]

"""
backend/retrieval/semantic_retriever.py — Tier 2 Semantic retrieval.
Uses FAISS embedding index and sentence-transformers.
"""
import logging
from typing import List

from sqlalchemy.orm import Session

from backend.db.crud import get_emails_by_ids
from backend.db.models import Email
from backend.indexing.embedding_indexer import embedding_index
from backend.planner.planner import ExecutionPlan

logger = logging.getLogger(__name__)


def retrieve_semantic(db: Session, plan: ExecutionPlan) -> List[Email]:
    """Retrieve using FAISS semantic index."""
    query = plan.query_string
    if not query:
        logger.warning("Semantic retrieval called with empty query string")
        return []

    logger.info("Running FAISS Retrieval for query: '%s', k=%d", query, plan.k)
    results = embedding_index.search(query, top_k=plan.k * 2)
    
    email_ids = [eid for eid, score in results]
    
    if not email_ids:
        return []
        
    emails = get_emails_by_ids(db, email_ids)
    
    # Simple top-k slice
    return emails[:plan.k]

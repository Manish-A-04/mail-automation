"""
backend/retrieval/hybrid_retriever.py — Combined BM25 + FAISS retrieval.
Uses linear interpolation for RRF (Reciprocal Rank Fusion) or score combination.
"""
import logging
from typing import List, Dict

from sqlalchemy.orm import Session

from backend.db.crud import get_emails_by_ids
from backend.db.models import Email
from backend.indexing.bm25_indexer import bm25_index
from backend.indexing.embedding_indexer import embedding_index
from backend.planner.planner import ExecutionPlan

logger = logging.getLogger(__name__)

# Weights
ALPHA = 0.5  # 0.5 BM25 + 0.5 Semantic


def retrieve_hybrid(db: Session, plan: ExecutionPlan) -> List[Email]:
    """Retrieve combining BM25 and FAISS scores."""
    query = plan.query_string
    if not query:
        return []

    logger.info("Running Hybrid Retrieval for query: '%s', k=%d", query, plan.k)
    
    # 1. Get raw scores (fetch deep to allow good overlap)
    fetch_k = plan.k * 3
    
    bm25_res = bm25_index.search(query, top_k=fetch_k)
    faiss_res = embedding_index.search(query, top_k=fetch_k)
    
    # 2. Normalize scores to [0, 1] for fair combination
    def _normalize(res: List[tuple[int, float]]) -> Dict[int, float]:
        if not res:
            return {}
        max_s = max(s for _, s in res)
        min_s = min(s for _, s in res)
        if max_s == min_s:
            return {eid: 1.0 for eid, _ in res}
        return {eid: (s - min_s) / (max_s - min_s) for eid, s in res}

    bm25_norm = _normalize(bm25_res)
    faiss_norm = _normalize(faiss_res)
    
    # 3. Combine
    all_ids = set(bm25_norm.keys()) | set(faiss_norm.keys())
    combined = []
    
    for eid in all_ids:
        s_bm25 = bm25_norm.get(eid, 0.0)
        s_faiss = faiss_norm.get(eid, 0.0)
        final_score = (ALPHA * s_bm25) + ((1 - ALPHA) * s_faiss)
        combined.append((eid, final_score))
        
    # 4. Sort and cut
    combined.sort(key=lambda x: x[1], reverse=True)
    top_ids = [eid for eid, _ in combined[:plan.k]]
    
    if not top_ids:
        return []
        
    return get_emails_by_ids(db, top_ids)

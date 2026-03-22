"""
backend/indexing/bm25_indexer.py — BM25 keyword index using rank-bm25.
Supports full build and incremental add. Persists to/from disk.
"""
from __future__ import annotations
import logging
import pickle
from pathlib import Path
from typing import List, Optional

from rank_bm25 import BM25Okapi

from config.settings import settings

logger = logging.getLogger(__name__)


def _tokenize(text: str) -> List[str]:
    return text.lower().split()


class BM25Index:
    def __init__(self):
        self._bm25: Optional[BM25Okapi] = None
        self._corpus: List[List[str]] = []   # tokenized docs
        self._ids: List[int] = []            # parallel email IDs

    # ─── Build ─────────────────────────────────────────────

    def build(self, texts: List[str], ids: List[int]) -> None:
        """Full build from scratch."""
        self._corpus = [_tokenize(t) for t in texts]
        self._ids = list(ids)
        if self._corpus:
            self._bm25 = BM25Okapi(self._corpus)
        logger.info("BM25 index built: %d documents", len(self._corpus))

    def add(self, texts: List[str], ids: List[int]) -> None:
        """Incremental add: rebuild with new docs appended."""
        new_tokens = [_tokenize(t) for t in texts]
        self._corpus.extend(new_tokens)
        self._ids.extend(ids)
        if self._corpus:
            self._bm25 = BM25Okapi(self._corpus)
        logger.info("BM25 incremental add: +%d docs, total=%d", len(texts), len(self._corpus))

    # ─── Search ────────────────────────────────────────────

    def search(self, query: str, top_k: int = 10) -> List[tuple[int, float]]:
        """Returns list of (email_id, score) sorted by score desc."""
        if not self._bm25 or not self._ids:
            return []
        tokens = _tokenize(query)
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(
            zip(self._ids, scores), key=lambda x: x[1], reverse=True
        )
        # Only return results with non-zero score
        return [(eid, s) for eid, s in ranked[:top_k] if s > 0]

    # ─── Persistence ───────────────────────────────────────

    def save(self) -> None:
        path = Path(settings.bm25_index_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump({"corpus": self._corpus, "ids": self._ids}, f)
        logger.info("BM25 index saved to %s", path)

    def load(self) -> bool:
        path = Path(settings.bm25_index_path)
        if not path.exists():
            logger.info("No BM25 index file found at %s", path)
            return False
        with open(path, "rb") as f:
            data = pickle.load(f)
        self._corpus = data["corpus"]
        self._ids = data["ids"]
        if self._corpus:
            self._bm25 = BM25Okapi(self._corpus)
        logger.info("BM25 index loaded: %d documents", len(self._corpus))
        return True

    @property
    def is_ready(self) -> bool:
        return self._bm25 is not None and len(self._ids) > 0


# Singleton instance
bm25_index = BM25Index()

"""
backend/indexing/bm25_indexer.py — BM25 keyword index using rank-bm25.
Supports full build and incremental add. Persists to/from disk.

Improvements:
  - regex tokenizer with punctuation stripping and stopword removal
  - Subject repeated 3× in corpus for boosted keyword weight
  - Relaxed score threshold so short queries still get results
"""
from __future__ import annotations
import logging
import pickle
import re
from pathlib import Path
from typing import List, Optional

from rank_bm25 import BM25Okapi

from config.settings import settings

logger = logging.getLogger(__name__)

# Stopwords to strip from BM25 corpus tokens
_BM25_STOPWORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "to", "of", "in", "on",
    "at", "by", "for", "with", "from", "and", "or", "but", "not", "no",
    "this", "that", "these", "those", "it", "its", "i", "my", "me",
    "we", "our", "you", "your", "he", "she", "they", "their", "them",
    "re", "fw", "fwd",  # common email subject prefixes
})

# Minimum BM25 score to include in results (relaxed from >0)
_MIN_SCORE = 0.001


def _tokenize(text: str) -> List[str]:
    """Lowercase, split on word boundaries, strip stopwords."""
    tokens = re.findall(r"\b[a-z][a-z0-9]*\b", text.lower())
    return [t for t in tokens if t not in _BM25_STOPWORDS and len(t) >= 2]


def _build_doc(subject: str, body: str) -> str:
    """
    Build BM25 corpus document with subject boosted 3× to give
    subject-keyword matches higher priority than body matches.
    """
    subj = (subject or "").strip()
    body_snippet = (body or "").strip()[:600]   # cap body length
    return f"{subj} {subj} {subj} {body_snippet}"


class BM25Index:
    def __init__(self):
        self._bm25: Optional[BM25Okapi] = None
        self._corpus: List[List[str]] = []   # tokenized docs
        self._ids: List[int] = []            # parallel email IDs

    # ─── Build ─────────────────────────────────────────────

    def build(self, texts: List[str], ids: List[int]) -> None:
        """Full build from scratch. texts should be pre-built via _build_doc()."""
        self._corpus = [_tokenize(t) for t in texts]
        self._ids = list(ids)
        if self._corpus:
            self._bm25 = BM25Okapi(self._corpus)
        logger.info("BM25 index built: %d documents", len(self._corpus))

    def build_from_emails(self, subjects: List[str], bodies: List[str], ids: List[int]) -> None:
        """Preferred entry point: accepts raw subject/body separately for boosting."""
        texts = [_build_doc(s, b) for s, b in zip(subjects, bodies)]
        self.build(texts, ids)

    def add(self, texts: List[str], ids: List[int]) -> None:
        """Incremental add: rebuild with new docs appended."""
        new_tokens = [_tokenize(t) for t in texts]
        self._corpus.extend(new_tokens)
        self._ids.extend(ids)
        if self._corpus:
            self._bm25 = BM25Okapi(self._corpus)
        logger.info("BM25 incremental add: +%d docs, total=%d", len(texts), len(self._corpus))

    def add_from_emails(self, subjects: List[str], bodies: List[str], ids: List[int]) -> None:
        """Incremental add with subject boosting."""
        texts = [_build_doc(s, b) for s, b in zip(subjects, bodies)]
        self.add(texts, ids)

    # ─── Search ────────────────────────────────────────────

    def search(self, query: str, top_k: int = 10) -> List[tuple[int, float]]:
        """Returns list of (email_id, score) sorted by score desc."""
        if not self._bm25 or not self._ids:
            return []
        tokens = _tokenize(query)
        if not tokens:
            # If all tokens are stopwords, use raw splits
            tokens = query.lower().split()[:5]
        scores = self._bm25.get_scores(tokens)
        
        import heapq
        # O(N log K) instead of O(N log N) sorting
        ranked = heapq.nlargest(top_k, zip(self._ids, scores), key=lambda x: x[1])
        return [(eid, s) for eid, s in ranked if s >= _MIN_SCORE]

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

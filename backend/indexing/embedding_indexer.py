"""
backend/indexing/embedding_indexer.py — FAISS semantic index using sentence-transformers.
Ultra-lightweight all-MiniLM-L6-v2 (384-dim). Supports incremental add.
"""
from __future__ import annotations
import logging
import pickle
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from config.settings import settings

logger = logging.getLogger(__name__)

# Lazy imports — avoid loading at startup if not needed
_model = None
_faiss = None


def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(settings.embedding_model)
        logger.info("Embedding model loaded: %s", settings.embedding_model)
    return _model


def _get_faiss():
    global _faiss
    if _faiss is None:
        import faiss as _f
        _faiss = _f
    return _faiss


class EmbeddingIndex:
    def __init__(self):
        self._index = None        # FAISS index
        self._ids: List[int] = [] # parallel email DB IDs

    def _encode(self, texts: List[str]) -> np.ndarray:
        model = _get_model()
        vecs = model.encode(texts, batch_size=32, show_progress_bar=False,
                            normalize_embeddings=True)
        return vecs.astype(np.float32)

    def _init_index(self, dim: int):
        faiss = _get_faiss()
        self._index = faiss.IndexFlatIP(dim)   # Inner product (cosine on normalized)

    # ─── Build ────────────────────────────────────────────

    def build(self, texts: List[str], ids: List[int]) -> None:
        if not texts:
            logger.info("No texts to embed")
            return
        vecs = self._encode(texts)
        self._init_index(vecs.shape[1])
        self._index.add(vecs)
        self._ids = list(ids)
        logger.info("FAISS index built: %d vectors (dim=%d)", len(ids), vecs.shape[1])

    def add(self, texts: List[str], ids: List[int]) -> None:
        if not texts:
            return
        vecs = self._encode(texts)
        if self._index is None:
            self._init_index(vecs.shape[1])
        self._index.add(vecs)
        self._ids.extend(ids)
        logger.info("FAISS incremental add: +%d vectors, total=%d", len(ids), len(self._ids))

    # ─── Search ───────────────────────────────────────────

    def search(self, query: str, top_k: int = 10) -> List[Tuple[int, float]]:
        if self._index is None or self._index.ntotal == 0:
            return []
        q_vec = self._encode([query])
        k = min(top_k, self._index.ntotal)
        scores, indices = self._index.search(q_vec, k)
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self._ids):
                continue
            results.append((self._ids[idx], float(score)))
        return results

    # ─── Persistence ──────────────────────────────────────

    def save(self) -> None:
        faiss = _get_faiss()
        faiss_path = Path(settings.faiss_index_path)
        id_path = Path(settings.id_map_path)
        faiss_path.parent.mkdir(parents=True, exist_ok=True)

        faiss.write_index(self._index, str(faiss_path))
        with open(id_path, "wb") as f:
            pickle.dump(self._ids, f)
        logger.info("FAISS index saved: %d vectors", len(self._ids))

    def load(self) -> bool:
        faiss = _get_faiss()
        faiss_path = Path(settings.faiss_index_path)
        id_path = Path(settings.id_map_path)

        if not faiss_path.exists() or not id_path.exists():
            logger.info("No FAISS index found at %s. (faiss_exists=%s, id_exists=%s)", 
                        faiss_path, faiss_path.exists(), id_path.exists())
            return False

        self._index = faiss.read_index(str(faiss_path))
        with open(id_path, "rb") as f:
            self._ids = pickle.load(f)
        logger.info("FAISS index loaded: %d vectors", len(self._ids))
        return True

    @property
    def is_ready(self) -> bool:
        return self._index is not None and self._index.ntotal > 0


# Singleton instance
embedding_index = EmbeddingIndex()

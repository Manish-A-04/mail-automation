"""
backend/agent/cache.py — Simple in-memory LRU Cache to avoid redundant LLM calls.
"""
import time
import hashlib
from collections import OrderedDict
from typing import Optional

from config.settings import settings


class QueryCache:
    def __init__(self, ttl_seconds: int = settings.cache_ttl_seconds, max_size: int = 100):
        self._ttl = ttl_seconds
        self._max_size = max_size
        self._cache: OrderedDict[str, tuple[str, float]] = OrderedDict()

    def _hash_query(self, query: str) -> str:
        return hashlib.md5(query.lower().strip().encode()).hexdigest()

    def get(self, query: str) -> Optional[str]:
        key = self._hash_query(query)
        if key in self._cache:
            result, timestamp = self._cache[key]
            if time.time() - timestamp < self._ttl:
                # Move to end (LRU)
                self._cache.move_to_end(key)
                return result
            else:
                del self._cache[key]
        return None

    def set(self, query: str, result: str) -> None:
        key = self._hash_query(query)
        self._cache[key] = (result, time.time())
        self._cache.move_to_end(key)
        
        # Evict oldest if full
        if len(self._cache) > self._max_size:
            self._cache.popitem(last=False)

    def clear(self) -> None:
        self._cache.clear()


# Singleton instance
query_cache = QueryCache()

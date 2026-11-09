from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional
from backend.chats.services.unified_connector.models import ResultCategory, StandardizedResult

logger = logging.getLogger(__name__)

DEFAULT_TTLS: Dict[ResultCategory, float] = {
    ResultCategory.NEWS: 600.0,          # 10 minutes
    ResultCategory.SHOPPING: 1800.0,     # 30 minutes
    ResultCategory.EDUCATION: 7200.0,    # 2 hours
    ResultCategory.RESEARCH: 14400.0,    # 4 hours
    ResultCategory.GOVERNMENT: 43200.0,  # 12 hours
    ResultCategory.WEB_SEARCH: 900.0,    # 15 minutes
}


from collections import OrderedDict

MAX_CONNECTOR_CACHE_ENTRIES = 500

class ConnectorCache:
    """Thread-safe bounded LRU in-memory cache for external connectors to preserve rate limits."""

    def __init__(self, max_entries: int = MAX_CONNECTOR_CACHE_ENTRIES) -> None:
        self.max_entries = max_entries
        self._cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def _make_key(self, category: ResultCategory, query: str, **kwargs: Any) -> str:
        serialized = json.dumps({"cat": category.value, "q": query.strip().lower(), "extra": kwargs}, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def get(self, category: ResultCategory, query: str, **kwargs: Any) -> Optional[List[StandardizedResult]]:
        key = self._make_key(category, query, **kwargs)
        now = time.time()
        with self._lock:
            entry = self._cache.get(key)
            if not entry:
                return None
            if now > entry["expires_at"]:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return entry["results"]

    def set(
        self,
        category: ResultCategory,
        query: str,
        results: List[StandardizedResult],
        ttl_seconds: Optional[float] = None,
        **kwargs: Any,
    ) -> None:
        key = self._make_key(category, query, **kwargs)
        ttl = ttl_seconds if ttl_seconds is not None else DEFAULT_TTLS.get(category, 900.0)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            elif len(self._cache) >= self.max_entries:
                self._cache.popitem(last=False)  # Evict oldest entry (LRU)
            self._cache[key] = {
                "results": results,
                "expires_at": time.time() + ttl,
            }

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


connector_cache = ConnectorCache()

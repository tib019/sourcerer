"""Rate-Limit pro Nutzer für Endpunkte, die Modell-Kosten erzeugen.

Mit Login kann sich jeder GitHub-Account anmelden — ohne Limit könnte ein
einzelner Nutzer beliebig viele LLM- und Embedding-Aufrufe auslösen.
Gleitendes Fenster im Speicher: genügt für eine Instanz (Railway, 1 Replika).
Bei mehreren Replikas gehört der Zähler in einen gemeinsamen Speicher (Redis).
"""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from app.errors import RateLimitExceededError


class RateLimiter:
    def __init__(
        self,
        limit: int,
        window_s: float = 3600.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``limit`` Aufrufe pro ``window_s`` Sekunden und Schlüssel; 0 = kein Limit."""
        self._limit = limit
        self._window_s = window_s
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._limit > 0

    def check(self, key: str) -> None:
        """Zählt einen Aufruf oder wirft ``RateLimitExceededError``."""
        if not self.enabled:
            return
        now = self._clock()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self._window_s:
                hits.popleft()
            if len(hits) >= self._limit:
                retry_after = max(1, math.ceil(hits[0] + self._window_s - now))
                raise RateLimitExceededError(
                    f"Zu viele Anfragen — Limit {self._limit} pro Stunde. "
                    f"Bitte in {retry_after} s erneut versuchen.",
                    retry_after=retry_after,
                )
            hits.append(now)

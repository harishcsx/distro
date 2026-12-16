"""In-memory event bus for live round progress and the transfer animation."""

from __future__ import annotations

import threading
import time
from collections import deque


class EventBus:
    def __init__(self, maxlen: int = 2000):
        self._events: deque[tuple[int, dict]] = deque(maxlen=maxlen)
        self._seq = 0
        self._lock = threading.Lock()

    def publish(self, event: dict) -> None:
        with self._lock:
            self._seq += 1
            self._events.append((self._seq, {"seq": self._seq, "ts": time.time(), **event}))

    def since(self, seq: int) -> list[dict]:
        with self._lock:
            return [e for s, e in self._events if s > seq]

    @property
    def last_seq(self) -> int:
        return self._seq


bus = EventBus()

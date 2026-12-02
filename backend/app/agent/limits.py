"""Daily message limit of the chat (``MAX_MESSAGES_PER_DAY``), per user (T20).

Kept in memory: the backend does not store conversations and the MVP runs one
process, so a restart gives everyone a fresh quota. Only messages answered by the
LLM count; fixed safety replies, missing keys and provider errors do not.
"""

from __future__ import annotations

import datetime as dt
import threading


class DailyLimiter:
    def __init__(self, max_per_day: int) -> None:
        self.max_per_day = max_per_day
        self._used: dict[tuple[int, dt.date], int] = {}
        self._lock = threading.Lock()

    def left(self, user_id: int, day: dt.date | None = None) -> int:
        day = day or dt.date.today()
        with self._lock:
            return max(0, self.max_per_day - self._used.get((user_id, day), 0))

    def consume(self, user_id: int, day: dt.date | None = None) -> int:
        """Count one message and return how many are left today."""
        day = day or dt.date.today()
        with self._lock:
            for key in [k for k in self._used if k[1] < day]:  # forget past days
                del self._used[key]
            used = self._used.get((user_id, day), 0) + 1
            self._used[(user_id, day)] = used
            return max(0, self.max_per_day - used)

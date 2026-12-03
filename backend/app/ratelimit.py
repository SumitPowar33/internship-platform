"""Login rate limit: 5 failed attempts per (IP, email) in 15 minutes.

In-memory, so it works per API process. Before running several processes in production,
move this to the database or Redis (noted in docs/PROGRESS.md).
"""

import time
from collections import defaultdict, deque
from threading import Lock

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60


class LoginLimiter:
    def __init__(self, max_failures: int = MAX_FAILURES, window: int = WINDOW_SECONDS, clock=time.monotonic):
        self.max_failures = max_failures
        self.window = window
        self.clock = clock
        self._failures: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _prune(self, key: tuple[str, str]) -> deque[float]:
        cutoff = self.clock() - self.window
        q = self._failures[key]
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def is_blocked(self, ip: str, email: str) -> bool:
        with self._lock:
            return len(self._prune((ip, email))) >= self.max_failures

    def record_failure(self, ip: str, email: str) -> None:
        with self._lock:
            self._prune((ip, email)).append(self.clock())

    def reset(self, ip: str, email: str) -> None:
        with self._lock:
            self._failures.pop((ip, email), None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


login_limiter = LoginLimiter()
# Sign-ups: at most 10 new accounts per IP address per hour (stops scripted fake accounts).
signup_limiter = LoginLimiter(max_failures=10, window=60 * 60)

"""In-memory limiter for failed logins, keyed by email. Resets on restart and is per process;
enough to stop password guessing against one account, not a substitute for a gateway-level limit."""
import time
from collections import defaultdict, deque

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60

_failures: dict[str, deque] = defaultdict(deque)


def _prune(key: str, now: float) -> deque:
    q = _failures[key]
    while q and now - q[0] > WINDOW_SECONDS:
        q.popleft()
    if not q:
        _failures.pop(key, None)
        return deque()
    return q


def is_blocked(key: str) -> bool:
    return len(_prune(key, time.monotonic())) >= MAX_FAILURES


def record_failure(key: str) -> None:
    _failures[key].append(time.monotonic())


def clear(key: str) -> None:
    _failures.pop(key, None)


def reset_all() -> None:
    _failures.clear()

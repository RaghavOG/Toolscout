"""How often each caller may ask, and how many of their calls may run at once.

Counted per user with signed tokens; with the shared token everyone is one caller. Counts are kept
in this process and start again on restart. For several servers set [limits] backend =
"module:factory": factory(root) returns an object whose take(key, rules) does what
MemoryCounts.take does, atomically.
"""

import logging
import math
import threading
import time
from bisect import bisect_right
from contextlib import contextmanager
from pathlib import Path

from toolscout import config
from toolscout.config import ToolError

log = logging.getLogger(__name__)

MINUTE, DAY = 60, 24 * 3600
PER_CALLER = ("calls_per_minute", "calls_per_day", "concurrent_calls")


class MemoryCounts:
    def __init__(self, root: Path | None = None, clock=time.monotonic):
        self.clock = clock
        self.seen: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def take(self, key: str, rules: list[tuple[int, int]]) -> float:
        """rules are (most requests, within seconds).

        Return 0 and count this request if every rule allows it. Otherwise count nothing and
        return how many seconds until it would be allowed.
        """
        with self.lock:
            now = self.clock()
            times = self.seen.setdefault(key, [])
            del times[:bisect_right(times, now - max(seconds for _, seconds in rules))]
            wait = 0.0
            for most, seconds in rules:
                first = bisect_right(times, now - seconds)
                if len(times) - first >= most:
                    # Room appears when enough of the oldest requests in this window have aged out.
                    wait = max(wait, times[len(times) - most] + seconds - now)
            if not wait:
                times.append(now)
            return wait


class Limiter:
    def __init__(self, root: Path, limits_for=None):
        self.root = root
        chosen_rules = config.load(root)["limits"]["per_caller"]
        # Your function: limits_for(caller) -> {"calls_per_minute": ..., ...} or None for the defaults.
        self.limits_for = limits_for or (config.plugin(root, chosen_rules) if chosen_rules else None)
        chosen = config.load(root)["limits"]["backend"]
        self.counts = MemoryCounts(root) if chosen == "memory" else config.plugin(root, chosen)(root)
        if not callable(getattr(self.counts, "take", None)):
            raise ToolError(f"{config.FILE}: limits.backend must return an object with a take(key, rules) method")
        self.running: dict[str, int] = {}
        self.lock = threading.Lock()

    def settings(self, caller) -> dict:
        """The limits for one caller: [limits], with whatever your limits_for function changes."""
        settings = dict(config.load(self.root)["limits"])
        if self.limits_for is None:
            return settings
        try:
            changes = self.limits_for(caller) or {}
            if not isinstance(changes, dict):
                raise TypeError("limits_for must return a dict or None")
            for name, value in changes.items():
                if name not in PER_CALLER or type(value) is not int or value < 0:
                    raise ValueError(f"limits_for: {name}={value!r} is not allowed. Use {PER_CALLER} with whole numbers")
            settings.update(changes)
        except Exception:  # without knowing the limits nobody gets through
            log.exception("limits_for failed")
            raise ToolError("Limits could not be checked. Try again later.") from None
        return settings

    def count(self, caller) -> None:
        """Count one request from this caller (None: not identified), or refuse it."""
        user = _user(caller)
        settings = self.settings(caller)
        rules = [(most, seconds) for most, seconds in ((settings["calls_per_minute"], MINUTE),
                                                       (settings["calls_per_day"], DAY)) if most]
        if not rules:
            return
        try:
            wait = float(self.counts.take(_key(user), rules))
        except Exception:  # without a working count nobody gets through
            log.exception("limits could not be checked")
            raise ToolError("Limits could not be checked. Try again later.") from None
        if wait > 0:
            log.warning("too many requests from %r", user or "the shared token")
            raise ToolError(f"Too many requests. Try again in {math.ceil(wait)} seconds.")

    @contextmanager
    def one_call(self, caller):
        """Hold one of this caller's places for running a tool."""
        most = self.settings(caller)["concurrent_calls"]
        key = _key(_user(caller))
        with self.lock:
            if most and self.running.get(key, 0) >= most:
                raise ToolError("Too many of your calls are running. Wait for one to finish.")
            self.running[key] = self.running.get(key, 0) + 1
        try:
            yield
        finally:
            with self.lock:
                self.running[key] -= 1
                if not self.running[key]:
                    del self.running[key]


def _user(caller) -> str:
    return caller.user_id if caller is not None else ""


def _key(user: str) -> str:
    # The prefix keeps a user who happens to be called "shared" apart from the shared token.
    return f"user:{user}" if user else "shared"

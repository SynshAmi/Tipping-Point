"""Per-1 s window metastability detector using gateway-observed signals."""

from collections import deque
from dataclasses import dataclass
from typing import Any


@dataclass
class StateChange:
    """Recorded transition between detector states."""

    t_s: float
    from_state: str
    to_state: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "t_s": round(self.t_s, 3),
            "from": self.from_state,
            "to": self.to_state,
            "reason": self.reason,
        }


class MetastabilityDetector:
    """Evaluates gateway health per 1 s window over a rolling 10 s horizon."""

    def __init__(
        self,
        window_s: float = 10.0,
        at_risk_429_rate: float = 0.20,
        at_risk_retry_share: float = 0.30,
        metastable_persist_s: float = 30.0,
    ) -> None:
        self.window_s = window_s
        self.at_risk_429_rate = at_risk_429_rate
        self.at_risk_retry_share = at_risk_retry_share
        self.metastable_persist_s = metastable_persist_s

        self.state: str = "healthy"
        self.changes: deque[StateChange] = deque(maxlen=10)
        self._last_eval_sec: int = -1

        # (timestamp, is_retry, forwarded, is_429)
        self._events: deque[tuple[float, bool, bool, bool]] = deque()
        self._at_risk_since_s: float | None = None
        self._spike_start_s: float | None = None

        # Baseline first-attempt rate (req/s) learned while healthy.
        self._healthy_first_attempts: int = 0
        self._healthy_seconds: int = 0
        self.baseline_first_attempt_rate: float | None = None

    def record(
        self, now: float, *, is_retry: bool, forwarded: bool, is_429: bool
    ) -> None:
        """Record one request outcome and advance per-second evaluation if needed."""
        self._events.append((now, is_retry, forwarded, is_429))
        self._prune(now)
        sec = int(now)
        if sec > self._last_eval_sec:
            self._last_eval_sec = sec
            self.evaluate(now)

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_s
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()

    def signals(self, now: float) -> dict[str, Any]:
        """Return current rolling signals at time `now`."""
        self._prune(now)
        total = len(self._events)
        retries = sum(1 for _, r, _, _ in self._events if r)
        firsts = total - retries
        forwarded = sum(1 for _, _, f, _ in self._events if f)
        up_429s = sum(1 for _, _, f, u in self._events if f and u)

        retry_share = retries / total if total > 0 else 0.0
        upstream_429_rate = up_429s / forwarded if forwarded > 0 else 0.0
        first_attempt_rate = firsts / self.window_s
        spike_age = (
            max(0.0, now - self._spike_start_s)
            if self._spike_start_s is not None
            else 0.0
        )
        return {
            "retry_share": round(retry_share, 4),
            "upstream_429_rate": round(upstream_429_rate, 4),
            "first_attempt_rate": round(first_attempt_rate, 2),
            "baseline_first_attempt_rate": (
                round(self.baseline_first_attempt_rate, 2)
                if self.baseline_first_attempt_rate is not None
                else None
            ),
            "time_since_spike_start_s": round(spike_age, 2),
        }

    def evaluate(self, now: float) -> str:
        """Advance detector state machine at time `now` and return new state."""
        sig = self.signals(now)
        r429 = sig["upstream_429_rate"]
        rshare = sig["retry_share"]
        fa_rate = sig["first_attempt_rate"]

        if r429 > self.at_risk_429_rate:
            if self._spike_start_s is None:
                self._spike_start_s = now
        elif self.state == "healthy":
            self._spike_start_s = None

        over_threshold = (
            r429 > self.at_risk_429_rate or rshare > self.at_risk_retry_share
        )

        if self.state == "healthy":
            # Update baseline first-attempt rate from healthy traffic.
            firsts_last_s = sum(
                1 for t, r, _, _ in self._events if not r and t >= now - 1.0
            )
            if firsts_last_s > 0:
                self._healthy_first_attempts += firsts_last_s
                self._healthy_seconds += 1
                if self._healthy_seconds >= 10:
                    self.baseline_first_attempt_rate = (
                        self._healthy_first_attempts / self._healthy_seconds
                    )
            if over_threshold:
                self._at_risk_since_s = now
                self._transition(now, "at_risk", f"429={r429:.2f}, retry_share={rshare:.2f}")
        elif self.state == "at_risk":
            if not over_threshold:
                self._at_risk_since_s = None
                self._spike_start_s = None
                self._transition(now, "healthy", "signals below threshold")
            else:
                persisted = now - (self._at_risk_since_s or now)
                baseline_ok = (
                    self.baseline_first_attempt_rate is None
                    or fa_rate <= self.baseline_first_attempt_rate * 1.15
                )
                if (
                    persisted > self.metastable_persist_s
                    and r429 > self.at_risk_429_rate
                    and baseline_ok
                ):
                    self._transition(
                        now,
                        "metastable",
                        f"at_risk {persisted:.1f}s, 429={r429:.2f}, first_rate={fa_rate:.1f}",
                    )
        elif self.state == "metastable":
            if not over_threshold:
                self._at_risk_since_s = None
                self._spike_start_s = None
                self._transition(now, "healthy", "recovered")

        return self.state

    def _transition(self, now: float, to_state: str, reason: str) -> None:
        if to_state == self.state:
            return
        self.changes.append(StateChange(now, self.state, to_state, reason))
        self.state = to_state

    def snapshot(self, now: float) -> dict[str, Any]:
        """Return JSON-serializable detector state, signals, and last 10 transitions."""
        return {
            "state": self.state,
            "signals": self.signals(now),
            "state_changes": [c.to_dict() for c in self.changes],
        }

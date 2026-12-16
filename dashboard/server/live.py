"""One live run: advances a Simulation second by second and reports each tick."""

from typing import Any

from tippingpoint.config import Config
from tippingpoint.engine import TOGGLES, Simulation

LIVE_DURATION_S = 1200.0
# MVP.md: goodput below 50% of baseline counts as metastable.
COLLAPSED_FRACTION = 0.5


def live_config() -> Config:
    """Return the starting config: bursts come only from inject_burst."""
    return Config(burst_enabled=False, total_duration_s=LIVE_DURATION_S)


class LiveRun:
    """Steps a simulation in 1 s ticks and applies controls between ticks."""

    def __init__(self, config: Config) -> None:
        self._sim = Simulation(config)
        self.config = self._sim.config
        self.now = 0

        self._baseline: float | None = None
        # Time since which goodput has been healthy; None while it is not.
        self._healthy_since: float | None = config.warmup_s
        self._burst_end_s: float | None = None
        self._burst_end_reported = True
        self._cooldowns_seen = 0
        self._events: list[dict[str, Any]] = []
        # Running totals at each second, for counters the collector keeps per run.
        self._unique_calls = [0]
        self._failed_task_accepted = [0]

    @property
    def finished(self) -> bool:
        return self.now >= self.config.total_duration_s

    @property
    def warming_up(self) -> bool:
        """True until the first baseline window is complete."""
        return self.now < self.config.burst_start_s

    def describe(self) -> dict[str, Any]:
        """Return the settings a client needs before the first tick."""
        cfg = self.config
        return {
            "seed": cfg.seed,
            "duration_s": cfg.total_duration_s,
            "policy": cfg.policy,
            "toggles": {name: getattr(cfg, name) for name in TOGGLES},
            "burst_fraction": cfg.burst_capacity_fraction,
            "burst_duration_s": cfg.burst_duration_s,
        }

    def set_policy(self, name: str) -> None:
        self._sim.set_policy(name)
        self._add_event("policy_switch", policy=name)

    def set_toggle(self, name: str, value: bool) -> None:
        self._sim.set_toggle(name, value)

    def inject_burst(self, fraction: float, duration_s: float) -> None:
        if self.finished:
            raise ValueError("Run has ended; reset to start a new one")
        self._sim.start_burst(fraction, duration_s)

        # After an outage the previous 60 s are not a baseline, so keep the old one.
        window_s = int(self.config.baseline_window_s)
        if (
            self._healthy_since is not None
            and self.now - self._healthy_since >= window_s
        ):
            self._baseline = self._goodput(window_s)
        self._healthy_since = None
        self._burst_end_s = self.now + duration_s
        self._burst_end_reported = False
        self._add_event("burst_start", fraction=fraction, duration_s=duration_s)

    def step(self) -> dict[str, Any]:
        """Advance one second and return its tick.

        `t` is the index of the finished 1 s bucket, as in the batch series. Event
        times are clock times, so an event at the end of bucket t has time t + 1.
        """
        self.now += 1
        self._sim.run_until(self.now)
        self._unique_calls.append(self._sim.metrics.unique_calls)
        self._failed_task_accepted.append(
            self._sim.metrics.failed_task_accepted_requests
        )

        goodput = self._goodput(int(self.config.rolling_window_s))
        if self.now == self.config.burst_start_s:
            self._baseline = self._goodput(int(self.config.baseline_window_s))
        self._update_health(goodput)
        self._collect_engine_events()

        metrics = self._sim.metrics
        t = self.now - 1
        tick = {
            "t": t,
            "goodput": goodput,
            "baseline": self._baseline,
            "requests_sent": metrics.requests_sent[t],
            "requests_accepted": metrics.requests_succeeded[t],
            "requests_rejected": metrics.requests_rejected[t],
            **self._rolling_ratios(),
            "status": self._status(),
            "seconds_since_burst_end": self._seconds_since_burst_end(),
            "events": self._events,
        }
        self._events = []
        return tick

    def _add_event(self, kind: str, **details: Any) -> None:
        self._events.append({"type": kind, "t": self.now, **details})

    def _goodput(self, window_s: int) -> float:
        """Mean completed tasks per second over the last window_s seconds."""
        start = max(0, self.now - window_s)
        done = self._sim.metrics.tasks_completed[start : self.now]
        return sum(done) / len(done)

    def _rolling_ratios(self) -> dict[str, float | None]:
        """MVP.md ratios over the rolling window; None when nothing happened.

        Rates divide by requests whose outcome was decided inside the window,
        which keeps them between 0 and 1.
        """
        metrics = self._sim.metrics
        start = max(0, self.now - int(self.config.rolling_window_s))
        window = slice(start, self.now)
        sent = sum(metrics.requests_sent[window])
        accepted = sum(metrics.requests_succeeded[window])
        rejected = sum(metrics.requests_rejected[window])
        useful = sum(metrics.tasks_completed[window]) * self.config.calls_per_task
        unique = self._unique_calls[self.now] - self._unique_calls[start]
        wasted = rejected + (
            self._failed_task_accepted[self.now] - self._failed_task_accepted[start]
        )
        return {
            "rate_429": _ratio(rejected, accepted + rejected),
            "amplification": _ratio(sent, unique),
            "wasted_request_share": _ratio(wasted, wasted + useful),
        }

    def _update_health(self, goodput: float) -> None:
        if self._baseline is None:
            return
        if self._healthy_since is not None:
            if goodput < COLLAPSED_FRACTION * self._baseline:
                self._healthy_since = None
            return
        # MVP.md: the recovery check starts once the window holds no burst seconds.
        window_is_clear = (
            self._burst_end_s is None
            or self.now >= self._burst_end_s + self.config.rolling_window_s
        )
        if (
            window_is_clear
            and goodput >= self.config.recovered_threshold * self._baseline
        ):
            self._healthy_since = self.now

    def _status(self) -> str:
        if self._healthy_since is not None:
            return "healthy"
        since_end = self._seconds_since_burst_end()
        if since_end is not None and since_end >= self.config.metastable_timeout_s:
            return "stuck"
        return "degraded"

    def _seconds_since_burst_end(self) -> float | None:
        if self._burst_end_s is None or self.now < self._burst_end_s:
            return None
        return self.now - self._burst_end_s

    def _collect_engine_events(self) -> None:
        if not self._burst_end_reported and self.now >= self._burst_end_s:
            self._burst_end_reported = True
            self._add_event("burst_end")
        triggers = self._sim.provider.cooldown_triggers
        if triggers > self._cooldowns_seen:
            self._cooldowns_seen = triggers
            self._add_event("cooldown_trigger")


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None

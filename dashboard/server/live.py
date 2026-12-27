"""One live run: advances a Simulation second by second and reports each tick."""

from dataclasses import replace
from typing import Any

from tippingpoint.config import Config
from tippingpoint.engine import TOGGLES, Simulation

# On the visible clock, which starts after warmup and the first baseline window.
LIVE_DURATION_S = 1200.0
LIVE_BURST_DURATION_S = 10.0
# Live status rule (D33): the window is also the wait before a run can be stuck,
# so a stuck run is judged on seconds after the burst only.
STATUS_WINDOW_S = 30
COLLAPSED_FRACTION = 0.5

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "openai-documented": dict(
        limiter="bucket",
        bucket_capacity_s=1.0,
        reject_cost="debit",
        failed_costs_quota=True,
        debt_floor_s=-60.0,
        retry_after_s=5.0,
    ),
    "groq-measured": dict(
        limiter="bucket",
        bucket_capacity_s=60.0,
        reject_cost="free",
        failed_costs_quota=False,
        debt_floor_s=0.0,
        retry_after_s=6.0,
    ),
    "gemini-measured": dict(
        limiter="sliding",
        window_s=60.0,
        reject_cost="free",
        failed_costs_quota=False,
        debt_floor_s=0.0,
        retry_after_s=None,  # Gemini sends no Retry-After: the SDK waits 0.5 s, then 1 s
    ),
}


def provider_name(cfg: Config) -> str:
    """Infer the active provider preset name from config fields."""
    if cfg.limiter == "sliding" and cfg.window_s >= 30.0 and not cfg.failed_costs_quota:
        return "gemini-measured"
    if cfg.limiter == "bucket" and cfg.bucket_capacity_s >= 30.0 and not cfg.failed_costs_quota:
        return "groq-measured"
    return "openai-documented"


def live_config() -> Config:
    """Return the starting config (D29); bursts come only from inject_burst."""
    config = Config(
        burst_enabled=False,
        burst_duration_s=LIVE_BURST_DURATION_S,
        failed_costs_quota=True,
    )
    return replace(config, total_duration_s=config.burst_start_s + LIVE_DURATION_S)


class LiveRun:
    """Steps a simulation in 1 s ticks and applies controls between ticks.

    A new run has already simulated warmup and the first baseline window. Every time
    it reports counts from there (the visible clock); `now` is engine time. A burst in
    the config waits at visible 0, like one injected before the start.
    """

    def __init__(self, config: Config) -> None:
        self._sim = Simulation(replace(config, burst_enabled=False))
        self.config = self._sim.config
        self.now = 0

        self._baseline: float | None = None
        self._status = "healthy"
        # Start of the current healthy stretch outside bursts; None when there is none.
        self._healthy_since: float | None = config.warmup_s
        self._burst_fraction = 1.0
        self._burst_end_s: float | None = None
        self._recovered = True
        self._metastable_confirmed = False
        self._burst_end_reported = True
        self._cooldowns_seen = 0
        self._events: list[dict[str, Any]] = []
        # Running totals at each second, for counters the collector keeps per run.
        self._unique_calls = [0]
        self._failed_task_accepted = [0]

        self._start_s = int(config.burst_start_s)
        while self.now < self._start_s:
            self._advance()
        self._baseline = self._goodput(int(config.baseline_window_s))
        self._cooldowns_seen = self._sim.provider.cooldown_triggers
        if config.burst_enabled:
            self.inject_burst(config.burst_capacity_fraction, config.burst_duration_s)

    @property
    def t(self) -> int:
        """Seconds on the visible clock."""
        return self.now - self._start_s

    @property
    def finished(self) -> bool:
        return self.now >= self.config.total_duration_s

    def describe(self) -> dict[str, Any]:
        """Return the current settings, and whether a burst waits for the next second."""
        cfg = self.config
        return {
            "seed": cfg.seed,
            "duration_s": cfg.total_duration_s - self._start_s,
            "rolling_window_s": cfg.rolling_window_s,
            "metastable_timeout_s": cfg.metastable_timeout_s,
            "policy": cfg.policy,
            "provider": provider_name(cfg),
            "toggles": {name: getattr(cfg, name) for name in TOGGLES},
            "burst_fraction": cfg.burst_capacity_fraction,
            "burst_duration_s": cfg.burst_duration_s,
            "burst_pending": any(e["type"] == "burst_start" for e in self._events),
            "scheduled_switch": self._scheduled_switch(),
        }

    def _scheduled_switch(self) -> dict[str, Any] | None:
        """The policy change the engine still has to make, on the visible clock."""
        if self.config.policy_switch_at is None:
            return None
        time_s, policy = self.config.policy_switch_at
        if time_s < self.now:
            return None
        return {"t": time_s - self._start_s, "policy": policy}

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
        self._recovered = False
        self._metastable_confirmed = False
        self._burst_fraction = fraction
        self._burst_end_s = self.now + duration_s
        self._burst_end_reported = False
        self._add_event("burst_start", fraction=fraction, duration_s=duration_s)

    def step(self) -> dict[str, Any]:
        """Advance one second and return its tick."""
        switch = self._scheduled_switch()
        if switch is not None and switch["t"] == self.t:
            self._add_event("policy_switch", policy=switch["policy"])
        self._advance()
        self._update_status()
        self._update_recovery()
        self._collect_engine_events()
        return self.tick()

    def _advance(self) -> None:
        self.now += 1
        self._sim.run_until(self.now)
        self._unique_calls.append(self._sim.metrics.unique_calls)
        self._failed_task_accepted.append(
            self._sim.metrics.failed_task_accepted_requests
        )

    def tick(self) -> dict[str, Any]:
        """Report the current second, with the events since the last report."""
        # The bucket just simulated, so a burst ending now still counts.
        in_burst = self._burst_end_s is not None and self.now <= self._burst_end_s
        metrics = self._sim.metrics
        bucket = self.now - 1
        tick = {
            "t": self.t,
            "goodput": self._goodput(int(self.config.rolling_window_s)),
            "baseline": self._baseline,
            "goodput_ratio": self._goodput_ratio(),
            "requests_sent": metrics.requests_sent[bucket],
            "requests_accepted": metrics.requests_succeeded[bucket],
            "requests_rejected": metrics.requests_rejected[bucket],
            "capacity": self.config.rpm_limit
            / 60
            * (self._burst_fraction if in_burst else 1.0),
            **self._rolling_ratios(),
            "status": self._status if self.t > 0 else "ready",
            "metastable_confirmed": self._metastable_confirmed,
            "seconds_since_burst_end": self._seconds_since_burst_end(),
            "events": self._events,
        }
        self._events = []
        return tick

    def _add_event(self, kind: str, **details: Any) -> None:
        self._events.append({"type": kind, "t": self.t, **details})

    def _goodput(self, window_s: int) -> float:
        """Mean completed tasks per second over the last window_s seconds."""
        start = max(0, self.now - window_s)
        done = self._sim.metrics.tasks_completed[start : self.now]
        return sum(done) / len(done)

    def _goodput_ratio(self) -> float:
        """Goodput against baseline, as used by the status rule and the goodput bar."""
        return self._goodput(STATUS_WINDOW_S) / self._baseline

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

    def _update_status(self) -> None:
        """Apply the live status rule (D33)."""
        if self._burst_end_s is None:
            return  # healthy until the first burst
        ratio = self._goodput_ratio()
        since_end = self._seconds_since_burst_end()
        burst_active = since_end is None
        near_burst = burst_active or since_end < STATUS_WINDOW_S
        # Away from a burst, normal arrival noise alone dips below the threshold.
        noise = (
            self._status == "healthy" and not near_burst and ratio >= COLLAPSED_FRACTION
        )

        if ratio >= self.config.recovered_threshold or noise:
            self._status = "healthy"
        elif not near_burst and ratio < COLLAPSED_FRACTION:
            self._status = "stuck"
        else:
            self._status = "degraded"

        if self._status != "healthy":
            self._healthy_since = None
        elif self._healthy_since is None and not burst_active:
            self._healthy_since = self.now

    def _update_recovery(self) -> None:
        """Track the research definition (MVP.md): no recovery within 300 s."""
        goodput = self._goodput(int(self.config.rolling_window_s))
        since_end = self._seconds_since_burst_end()
        if self._recovered or since_end is None:
            return
        if (
            since_end >= self.config.rolling_window_s
            and goodput >= self.config.recovered_threshold * self._baseline
        ):
            self._recovered = True
        elif since_end >= self.config.metastable_timeout_s:
            self._metastable_confirmed = True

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

"""Run E4b rescue: switch a stuck sdk_default run to another policy mid-run."""

import csv
import multiprocessing
from pathlib import Path
from typing import Any

import numpy as np

from tippingpoint.config import Config
from tippingpoint.engine import Simulation

POLICIES = [
    "retry_budget",
    "circuit_breaker",
    "admission_control",
    "backoff_jitter",
    "no_retry",
]
SEEDS = list(range(1, 6))
SWITCH_AFTER_BURST_END_S = 60
RESCUE_WINDOW_S = 300
MAX_WAVE_LAG_S = 10
OUT_CSV = Path("results/E4b.csv")


def _retry_wave(rejected: np.ndarray) -> tuple[int | None, float | None]:
    """Return the lag at which rejections repeat most strongly, and how strongly.

    None for recovered runs: after the first seconds they have too few rejections.
    """
    settled = rejected[60:]
    if settled.mean() < 1.0:
        return None, None
    lags = range(2, MAX_WAVE_LAG_S + 1)
    corr = [float(np.corrcoef(settled[:-k], settled[k:])[0, 1]) for k in lags]
    best = int(np.argmax(corr))
    return lags[best], corr[best]


def run_rescue(
    policy: str, seed: int, retry_after_jitter_s: float = 0.0
) -> dict[str, Any]:
    """Let sdk_default get stuck, switch to `policy`, and measure what follows."""
    cfg = Config(
        policy="sdk_default",
        burst_capacity_fraction=0.2,
        burst_duration_s=30.0,
        failed_costs_quota=True,
        retry_after_jitter_s=retry_after_jitter_s,
        seed=seed,
    )
    switch_s = int(cfg.burst_start_s + cfg.burst_duration_s) + SWITCH_AFTER_BURST_END_S
    end_s = switch_s + RESCUE_WINDOW_S
    sim = Simulation(cfg)
    sim.run_until(switch_s)
    sim.set_policy(policy)
    sim.run_until(end_s)
    result = sim.result()
    series = result["series"]
    baseline = result["summary"]["baseline_goodput"]
    rolling = series["rolling_goodput"]

    # rolling[t - 1] covers the seconds up to t.
    recovered_at = next(
        (
            t
            for t in range(switch_s + 1, end_s + 1)
            if rolling[t - 1] >= cfg.recovered_threshold * baseline
        ),
        None,
    )
    sent, rejected, shed, arrived = (
        np.array(series[key][switch_s:end_s])
        for key in ("requests_sent", "requests_rejected", "tasks_shed", "tasks_arrived")
    )
    wave_period_s, wave_autocorr = _retry_wave(rejected)
    return {
        "policy": policy,
        "seed": seed,
        "goodput_ratio_at_switch": rolling[switch_s - 1] / baseline,
        "recovered": recovered_at is not None,
        "time_to_recover_s": recovered_at - switch_s if recovered_at else None,
        "goodput_ratio_last_120s": (
            float(np.mean(series["tasks_completed"][end_s - 120 : end_s])) / baseline
        ),
        # Means over the whole window after the switch.
        "requests_sent_per_s": float(sent.mean()),
        "rate_429": float(rejected.sum() / sent.sum()),
        "shed_share": float(shed.sum() / arrived.sum()),
        "share_of_seconds_over_capacity": float((sent > cfg.rpm_limit / 60).mean()),
        "rejection_wave_period_s": wave_period_s,
        "rejection_wave_autocorr": wave_autocorr,
    }


def main() -> None:
    with multiprocessing.Pool() as pool:
        rows = pool.starmap(run_rescue, [(p, s) for p in POLICIES for s in SEEDS])

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print("policy | recovered | median time s | median goodput ratio, last 120 s")
    for policy in POLICIES:
        runs = [r for r in rows if r["policy"] == policy]
        times = [r["time_to_recover_s"] for r in runs if r["recovered"]]
        median_time = float(np.median(times)) if times else None
        final = float(np.median([r["goodput_ratio_last_120s"] for r in runs]))
        print(f"{policy} | {len(times)}/{len(runs)} | {median_time} | {final:.2f}")


if __name__ == "__main__":
    main()

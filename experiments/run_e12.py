"""Run E12: replay gateway MetastabilityDetector on >= 6 hours of normal/spiky traffic."""

import csv
import math
import multiprocessing
from pathlib import Path
from typing import Any

from gateway.detector import MetastabilityDetector
from tippingpoint.config import Config
from tippingpoint.engine import Simulation

SEEDS = list(range(1, 13))  # 12 seeds * 1800 s = 6.0 hours per variant
DURATION_S = 1800.0
SPIKE_TIMES = [300.0, 600.0, 900.0, 1200.0, 1500.0]
OUT_CSV = Path("results/e12_detector_fa.csv")


def _run_one(variant: str, seed: int) -> dict[str, Any]:
    cfg = Config(
        policy="sdk_default",
        baseline_utilization=0.8,
        failed_costs_quota=True,
        burst_enabled=False,
        total_duration_s=DURATION_S,
        seed=seed,
    )
    sim = Simulation(cfg)
    if variant == "short_spikes":
        for t_sp in SPIKE_TIMES:
            sim.provider.start_burst(t_sp, 0.7, 2.0)

    detector = MetastabilityDetector()
    prev_unique = 0
    false_alarms = 0
    at_risk_events = 0

    for sec in range(1, int(DURATION_S) + 1):
        sim.run_until(float(sec))
        b = sec - 1
        firsts = sim.metrics.unique_calls - prev_unique
        prev_unique = sim.metrics.unique_calls
        sent = sim.metrics.requests_sent[b]
        retries = max(0, sent - firsts)
        rejected = sim.metrics.requests_rejected[b]
        succeeded = sim.metrics.requests_succeeded[b]
        total_outcomes = succeeded + rejected

        t_mid = sec - 0.5
        for i in range(total_outcomes):
            is_retry = i >= firsts
            is_429 = i < rejected
            prev_state = detector.state
            detector.record(t_mid, is_retry=is_retry, forwarded=True, is_429=is_429)
            if detector.state != prev_state:
                if detector.state == "metastable":
                    false_alarms += 1
                elif detector.state == "at_risk":
                    at_risk_events += 1

        prev_state = detector.state
        detector.evaluate(float(sec))
        if detector.state != prev_state:
            if detector.state == "metastable":
                false_alarms += 1
            elif detector.state == "at_risk":
                at_risk_events += 1

    res = sim.result()
    return {
        "variant": variant,
        "seed": seed,
        "duration_s": DURATION_S,
        "false_alarms": false_alarms,
        "at_risk_events": at_risk_events,
        "final_goodput_ratio": round(res["summary"]["final_goodput_ratio"], 4),
        "metastable": res["summary"]["metastable"],
    }


def _poisson_95_upper(k: int, hours: float) -> float:
    if k == 0:
        return round(-math.log(0.05) / hours, 3)
    # Normal-approx / Garwood fallback for small k
    return round((k + 1.96 * math.sqrt(k + 1) + 1.0) / hours, 3)


def main() -> None:
    tasks = [(v, s) for v in ("normal_80pct", "short_spikes") for s in SEEDS]
    with multiprocessing.Pool() as pool:
        rows = pool.starmap(_run_one, tasks)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    for v in ("normal_80pct", "short_spikes"):
        sub = [r for r in rows if r["variant"] == v]
        hrs = sum(r["duration_s"] for r in sub) / 3600.0
        fa = sum(r["false_alarms"] for r in sub)
        ar = sum(r["at_risk_events"] for r in sub)
        ub = _poisson_95_upper(fa, hrs)
        print(f"{v:14s}: {hrs:.1f}h, false_alarms={fa}, rate={fa/hrs:.3f}/hr (95% UB <= {ub}/hr), at_risk={ar}")


if __name__ == "__main__":
    main()

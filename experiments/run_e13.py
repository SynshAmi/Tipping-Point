"""Run E13: Retry-After sensitivity (fixed 5s, random 1-10s, missing -> exp backoff)."""

import csv
import multiprocessing
from pathlib import Path
from typing import Any

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation

SEEDS = [1, 2, 3, 4, 5]
DURATIONS = [2.0, 10.0, 30.0]
VARIANTS: list[tuple[str, dict[str, Any]]] = [
    ("fixed_5s", dict(retry_after_s=5.0, retry_after_jitter_s=0.0)),
    ("random_1_10s", dict(retry_after_s=1.0, retry_after_jitter_s=9.0)),
    ("missing", dict(retry_after_s=None, retry_after_jitter_s=0.0)),
]
OUT_CSV = Path("results/e13_retry_after.csv")


def _run_one(name: str, kw: dict[str, Any], dur: float, seed: int) -> dict[str, Any]:
    cfg = Config(
        policy="sdk_default",
        baseline_utilization=0.8,
        burst_capacity_fraction=0.1,
        burst_duration_s=dur,
        failed_costs_quota=True,
        seed=seed,
        **kw,
    )
    s = run_simulation(cfg)["summary"]
    return {
        "variant": name,
        "burst_duration_s": dur,
        "seed": seed,
        "metastable": s["metastable"],
        "recovery_time_s": s["recovery_time_s"],
        "final_goodput_ratio": round(s["final_goodput_ratio"], 4),
    }


def main() -> None:
    tasks = [(n, kw, d, s) for n, kw in VARIANTS for d in DURATIONS for s in SEEDS]
    with multiprocessing.Pool() as pool:
        rows = pool.starmap(_run_one, tasks)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    for n, _ in VARIANTS:
        parts = []
        for d in DURATIONS:
            sub = [r for r in rows if r["variant"] == n and r["burst_duration_s"] == d]
            k = sum(1 for r in sub if r["metastable"])
            parts.append(f"{int(d)}s: {k}/5")
        print(f"{n:14s} | " + " | ".join(parts))


if __name__ == "__main__":
    main()

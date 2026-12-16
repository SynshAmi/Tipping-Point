"""Run E3 sustaining-effect isolation across seeds 1..5."""

import csv
import multiprocessing
from pathlib import Path
from typing import Any

import numpy as np

from experiments.isolation_diagnostics import POLICIES, TOGGLE_SETS
from tippingpoint.config import Config
from tippingpoint.engine import run_simulation

SEEDS = [1, 2, 3, 4, 5]


def _run_one(task: tuple[str, str, dict[str, Any], int]) -> dict[str, Any]:
    policy, label, toggles, seed = task
    cfg = Config(policy=policy, seed=seed, **toggles)
    s = run_simulation(cfg)["summary"]
    return {
        "policy": policy,
        "toggles": label,
        "seed": seed,
        **s,
    }


def main() -> None:
    tasks = [
        (policy, label, toggles, seed)
        for policy in POLICIES
        for label, toggles in TOGGLE_SETS
        for seed in SEEDS
    ]
    with multiprocessing.Pool() as pool:
        raw_rows = pool.map(_run_one, tasks)

    agg_rows: list[dict[str, Any]] = []
    for policy in POLICIES:
        for label, _ in TOGGLE_SETS:
            cell = [
                r
                for r in raw_rows
                if r["policy"] == policy and r["toggles"] == label
            ]
            frac_meta = sum(1 for r in cell if r["metastable"]) / len(cell)
            rec_times = [
                float(r["recovery_time_s"])
                for r in cell
                if not r["metastable"] and r["recovery_time_s"] is not None
            ]
            med_rec = (
                round(float(np.median(rec_times)), 1) if rec_times else None
            )
            med_amp = round(
                float(np.median([r["retry_amplification"] for r in cell])), 2
            )
            med_wrs = round(
                float(np.median([r["wasted_request_share"] for r in cell])), 4
            )
            agg_rows.append(
                {
                    "policy": policy,
                    "toggles": label,
                    "fraction_metastable": frac_meta,
                    "median_recovery_time_s": med_rec,
                    "median_amplification": med_amp,
                    "median_wasted_request_share": med_wrs,
                }
            )

    out_csv = Path("results/E3.csv")
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(agg_rows[0].keys()))
        writer.writeheader()
        writer.writerows(agg_rows)

    header = (
        "policy",
        "toggles",
        "fraction_metastable",
        "median_recovery_time_s",
        "median_amplification",
        "median_wasted_request_share",
    )
    print(" | ".join(header))
    print(" | ".join(["---"] * len(header)))
    for r in agg_rows:
        print(
            f"{r['policy']} | {r['toggles']} | {r['fraction_metastable']:.2f} | "
            f"{r['median_recovery_time_s']} | {r['median_amplification']:.2f} | "
            f"{r['median_wasted_request_share']:.4f}"
        )


if __name__ == "__main__":
    main()

"""Run E4f policy comparison: burst recovery (failed_costs_quota only) and normal-load overhead."""

import csv
import multiprocessing
from pathlib import Path
from typing import Any

import numpy as np

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation

POLICIES = [
    "no_retry",
    "sdk_default",
    "backoff_jitter",
    "retry_budget",
    "circuit_breaker",
    "admission_control",
]
SEEDS = list(range(1, 11))


def _run_one(task: tuple[str, bool, int]) -> dict[str, Any]:
    policy, burst_enabled, seed = task
    cfg = Config(
        policy=policy,
        burst_enabled=burst_enabled,
        burst_capacity_fraction=0.2,
        burst_duration_s=30.0,
        failed_costs_quota=True,
        context_inflation=False,
        key_cooldown=False,
        seed=seed,
    )
    res = run_simulation(cfg)
    s = res["summary"]
    warmup_idx = int(cfg.warmup_s)
    post_warmup_gp = (
        sum(res["series"]["tasks_completed"][warmup_idx:])
        / (cfg.total_duration_s - cfg.warmup_s)
    )
    arr = s["tasks_arrived"]
    shed_pct = 100.0 * s["tasks_shed"] / arr if arr > 0 else 0.0
    fail_pct = 100.0 * s["tasks_failed"] / arr if arr > 0 else 0.0
    return {
        "policy": policy,
        "burst_enabled": burst_enabled,
        "seed": seed,
        "post_warmup_goodput": post_warmup_gp,
        "shed_pct": shed_pct,
        "fail_pct": fail_pct,
        **s,
    }


def main() -> None:
    tasks = [
        (p, True, s) for p in POLICIES for s in SEEDS
    ] + [
        (p, False, s) for p in ["no_retry"] + POLICIES for s in SEEDS
    ]
    with multiprocessing.Pool() as pool:
        raw = pool.map(_run_one, tasks)

    sdk_norm_by_seed = {
        r["seed"]: r["post_warmup_goodput"]
        for r in raw
        if r["policy"] == "sdk_default" and not r["burst_enabled"]
    }
    no_retry_norm_by_seed = {
        r["seed"]: r["post_warmup_goodput"]
        for r in raw
        if r["policy"] == "no_retry" and not r["burst_enabled"]
    }

    rows: list[dict[str, Any]] = []
    for policy in POLICIES:
        burst_runs = [
            r for r in raw if r["policy"] == policy and r["burst_enabled"]
        ]
        norm_runs = [
            r for r in raw if r["policy"] == policy and not r["burst_enabled"]
        ]
        frac_meta = sum(1 for r in burst_runs if r["metastable"]) / len(burst_runs)
        rec_times = [
            float(r["recovery_time_s"])
            for r in burst_runs
            if not r["metastable"] and r["recovery_time_s"] is not None
        ]
        med_rec = round(float(np.median(rec_times)), 1) if rec_times else None
        med_final = round(
            float(np.median([r["final_goodput_ratio"] for r in burst_runs])), 4
        )
        med_shed = int(np.median([r["tasks_shed"] for r in burst_runs]))

        vs_sdk = [
            100.0 * r["post_warmup_goodput"] / sdk_norm_by_seed[r["seed"]]
            for r in norm_runs
        ]
        vs_no_retry = [
            100.0 * r["post_warmup_goodput"] / no_retry_norm_by_seed[r["seed"]]
            for r in norm_runs
        ]
        rows.append(
            {
                "policy": policy,
                "fraction_metastable": frac_meta,
                "median_recovery_time_s": med_rec,
                "median_final_goodput_ratio": med_final,
                "median_tasks_shed": med_shed,
                "normal_load_vs_sdk_pct": round(float(np.mean(vs_sdk)), 2),
                "normal_load_vs_no_retry_pct": round(float(np.mean(vs_no_retry)), 2),
                "normal_load_shed_pct": round(
                    float(np.mean([r["shed_pct"] for r in norm_runs])), 2
                ),
                "normal_load_fail_pct": round(
                    float(np.mean([r["fail_pct"] for r in norm_runs])), 2
                ),
            }
        )

    out_csv = Path("results/E4f.csv")
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    header = (
        "policy",
        "fraction_metastable",
        "median_recovery_time_s",
        "median_final_goodput_ratio",
        "median_tasks_shed",
        "vs_sdk_pct",
        "vs_no_retry_pct",
        "norm_shed_pct",
        "norm_fail_pct",
    )
    print(" | ".join(header))
    print(" | ".join(["---"] * len(header)))
    for r in rows:
        print(
            f"{r['policy']} | {r['fraction_metastable']:.2f} | "
            f"{r['median_recovery_time_s']} | {r['median_final_goodput_ratio']:.4f} | "
            f"{r['median_tasks_shed']} | {r['normal_load_vs_sdk_pct']:.2f}% | "
            f"{r['normal_load_vs_no_retry_pct']:.2f}% | "
            f"{r['normal_load_shed_pct']:.2f}% | {r['normal_load_fail_pct']:.2f}%"
        )


if __name__ == "__main__":
    main()

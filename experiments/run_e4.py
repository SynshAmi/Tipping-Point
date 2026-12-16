"""Run E4 policy comparison: burst recovery (all toggles on) and normal-load overhead."""

import csv
import multiprocessing
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation

POLICIES = [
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
        failed_costs_quota=True,
        context_inflation=True,
        key_cooldown=True,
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

    e4_rows: list[dict[str, Any]] = []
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
        med_rec = (
            round(float(np.median(rec_times)), 1) if rec_times else None
        )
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
        norm_vs_sdk_pct = round(float(np.mean(vs_sdk)), 2)
        norm_vs_no_retry_pct = round(float(np.mean(vs_no_retry)), 2)
        norm_shed_pct = round(float(np.mean([r["shed_pct"] for r in norm_runs])), 2)
        norm_fail_pct = round(float(np.mean([r["fail_pct"] for r in norm_runs])), 2)

        e4_rows.append(
            {
                "policy": policy,
                "fraction_metastable": frac_meta,
                "median_recovery_time_s": med_rec,
                "median_final_goodput_ratio": med_final,
                "median_tasks_shed": med_shed,
                "normal_load_vs_sdk_pct": norm_vs_sdk_pct,
                "normal_load_vs_no_retry_pct": norm_vs_no_retry_pct,
                "normal_load_shed_pct": norm_shed_pct,
                "normal_load_fail_pct": norm_fail_pct,
            }
        )

    out_csv = Path("results/E4.csv")
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(e4_rows[0].keys()))
        w.writeheader()
        w.writerows(e4_rows)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    names = [r["policy"] for r in e4_rows]
    ax1.bar(names, [r["fraction_metastable"] for r in e4_rows], color="tomato")
    ax1.set_ylim(0, 1.05)
    ax1.set_ylabel("Fraction metastable")
    ax1.set_title("E4: Metastable Rate (all toggles on, seeds 1..10)")
    ax1.tick_params(axis="x", rotation=25)

    ax2.bar(
        names,
        [r["normal_load_vs_sdk_pct"] for r in e4_rows],
        color="steelblue",
    )
    ax2.axhline(95.0, color="green", linestyle="--", label="95% target")
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("Normal-load goodput (% of sdk_default)")
    ax2.set_title("E4: Normal-Load Throughput")
    ax2.tick_params(axis="x", rotation=25)
    ax2.legend()

    fig.tight_layout()
    fig.savefig("results/E4.png", dpi=150)
    plt.close(fig)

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
    for r in e4_rows:
        print(
            f"{r['policy']} | {r['fraction_metastable']:.2f} | "
            f"{r['median_recovery_time_s']} | {r['median_final_goodput_ratio']:.4f} | "
            f"{r['median_tasks_shed']} | {r['normal_load_vs_sdk_pct']:.2f}% | "
            f"{r['normal_load_vs_no_retry_pct']:.2f}% | "
            f"{r['normal_load_shed_pct']:.2f}% | {r['normal_load_fail_pct']:.2f}%"
        )


if __name__ == "__main__":
    main()

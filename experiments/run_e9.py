"""Run E9 accounting sensitivity experiment and rescue sub-grid."""

import csv
import multiprocessing
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from tippingpoint.config import Config
from tippingpoint.engine import Simulation, run_simulation

SEEDS = [1, 2, 3, 4, 5]
DURATIONS = [2.0, 10.0, 30.0]

MODES: list[tuple[str, dict[str, Any]]] = [
    ("bucket_debit_floor60", dict(limiter="bucket", reject_cost="debit", debt_floor_s=-60.0)),
    ("bucket_debit_floor0", dict(limiter="bucket", reject_cost="debit", debt_floor_s=0.0)),
    ("bucket_free", dict(limiter="bucket", reject_cost="free", debt_floor_s=-60.0)),
    ("sliding_1s_debit", dict(limiter="sliding", window_s=1.0, reject_cost="debit")),
    ("sliding_10s_debit", dict(limiter="sliding", window_s=10.0, reject_cost="debit")),
    ("sliding_60s_debit", dict(limiter="sliding", window_s=60.0, reject_cost="debit")),
]

RESCUE_POLICIES: list[tuple[str, str, float | None]] = [
    ("retry_budget", "retry_budget", None),
    ("admission_50", "admission_control", 0.50),
    ("admission_35", "admission_control", 0.35),
    ("admission_25", "admission_control", 0.25),
    ("admission_10", "admission_control", 0.10),
    ("backoff_jitter", "backoff_jitter", None),
]

SWITCH_AFTER_BURST_END_S = 60
RESCUE_WINDOW_S = 300
OUT_MAIN = Path("results/e9_main.csv")
OUT_RESCUE = Path("results/e9_rescue.csv")
OUT_PNG = Path("results/e9.png")


def _burst_offset(seed: int) -> float:
    return float(np.random.default_rng(10_000 + seed).uniform(0.0, 1.0))


def _run_main_one(mode_name: str, mode_kw: dict[str, Any], dur: float, seed: int) -> dict[str, Any]:
    offset = _burst_offset(seed)
    cfg = Config(
        policy="sdk_default",
        baseline_utilization=0.8,
        burst_capacity_fraction=0.1,
        burst_duration_s=dur,
        warmup_s=60.0 + offset,
        failed_costs_quota=True,
        seed=seed,
        **mode_kw,
    )
    res = run_simulation(cfg)
    s = res["summary"]
    return {
        "mode": mode_name,
        "burst_duration_s": dur,
        "seed": seed,
        "burst_offset_s": round(offset, 4),
        "baseline_goodput": round(s["baseline_goodput"], 4),
        "metastable": s["metastable"],
        "relapsed": s["relapsed"],
        "tipped": s["metastable"] or s["relapsed"],
        "recovery_time_s": s["recovery_time_s"],
        "final_goodput_ratio": round(s["final_goodput_ratio"], 4),
        "amplification": round(s["retry_amplification"], 4),
    }


def _run_rescue_one(
    mode_name: str,
    mode_kw: dict[str, Any],
    dur: float,
    seed: int,
    rescue_label: str,
    policy: str,
    cap: float | None,
) -> dict[str, Any]:
    offset = _burst_offset(seed)
    cfg = Config(
        policy="sdk_default",
        baseline_utilization=0.8,
        burst_capacity_fraction=0.1,
        burst_duration_s=dur,
        warmup_s=60.0 + offset,
        failed_costs_quota=True,
        admission_cap=cap,
        seed=seed,
        **mode_kw,
    )
    switch_s = int(cfg.burst_start_s + cfg.burst_duration_s) + SWITCH_AFTER_BURST_END_S
    cfg.policy_switch_at = (switch_s, policy)
    end_s = switch_s + RESCUE_WINDOW_S
    sim = Simulation(cfg)
    sim.run_until(end_s)
    res = sim.result()
    series = res["series"]
    baseline = res["summary"]["baseline_goodput"]
    rolling = series["rolling_goodput"]

    recovered_at = next(
        (
            t
            for t in range(switch_s + 1, end_s + 1)
            if rolling[t - 1] >= cfg.recovered_threshold * baseline
        ),
        None,
    )
    sent = np.array(series["requests_sent"][switch_s:end_s])
    rejected = np.array(series["requests_rejected"][switch_s:end_s])
    post_goodput = float(np.mean(series["tasks_completed"][end_s - 120 : end_s])) / baseline
    rate_429 = float(rejected.sum() / sent.sum()) if sent.sum() > 0 else 0.0
    sustained = (recovered_at is not None) and (post_goodput >= cfg.recovered_threshold)

    return {
        "mode": mode_name,
        "burst_duration_s": dur,
        "seed": seed,
        "rescue_policy": rescue_label,
        "rescued": sustained,
        "first_crossing": recovered_at is not None,
        "time_to_recover_s": recovered_at - switch_s if sustained else None,
        "post_rescue_goodput": round(post_goodput, 4),
        "post_rescue_429_rate": round(rate_429, 4),
    }


def _run_drain_release_one(cap: float, seed: int) -> dict[str, Any]:
    """Switch to admission_control with `cap` for 30 s, then release cap."""
    dur = 10.0
    offset = _burst_offset(seed)
    cfg = Config(
        policy="sdk_default",
        baseline_utilization=0.8,
        burst_capacity_fraction=0.1,
        burst_duration_s=dur,
        warmup_s=60.0 + offset,
        failed_costs_quota=True,
        admission_cap=cap,
        seed=seed,
    )
    switch_s = int(cfg.burst_start_s + dur) + SWITCH_AFTER_BURST_END_S
    release_s = switch_s + 30
    end_s = switch_s + RESCUE_WINDOW_S

    sim = Simulation(cfg)
    sim.run_until(switch_s)
    sim.set_policy("admission_control")
    sim.run_until(release_s)
    sim.config.admission_cap = None
    sim.set_policy("admission_control")
    sim.run_until(end_s)

    res = sim.result()
    series = res["series"]
    baseline = res["summary"]["baseline_goodput"]
    rolling = series["rolling_goodput"]
    recovered_at = next(
        (
            t
            for t in range(switch_s + 1, end_s + 1)
            if rolling[t - 1] >= cfg.recovered_threshold * baseline
        ),
        None,
    )
    sent = np.array(series["requests_sent"][switch_s:end_s])
    rejected = np.array(series["requests_rejected"][switch_s:end_s])
    post_goodput = float(np.mean(series["tasks_completed"][end_s - 120 : end_s])) / baseline
    rate_429 = float(rejected.sum() / sent.sum()) if sent.sum() > 0 else 0.0
    sustained = (recovered_at is not None) and (post_goodput >= cfg.recovered_threshold)
    return {
        "cap": cap,
        "seed": seed,
        "rescued": sustained,
        "time_to_recover_s": recovered_at - switch_s if sustained else None,
        "post_rescue_goodput": round(post_goodput, 4),
        "post_rescue_429_rate": round(rate_429, 4),
    }


def _plot(main_rows: list[dict[str, Any]], rescue_rows: list[dict[str, Any]]) -> None:
    mode_names = [m[0] for m in MODES]
    grid = np.zeros((len(mode_names), len(DURATIONS)), dtype=float)
    for i, m in enumerate(mode_names):
        for j, d in enumerate(DURATIONS):
            cell = [r for r in main_rows if r["mode"] == m and r["burst_duration_s"] == d]
            grid[i, j] = sum(1 for r in cell if r["tipped"]) / len(cell)

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [1, 1.3]})
    im = axes[0].imshow(grid, aspect="auto", cmap="RdYlGn_r", vmin=0.0, vmax=1.0)
    axes[0].set_xticks(range(len(DURATIONS)))
    axes[0].set_xticklabels([f"{int(d)}s" for d in DURATIONS])
    axes[0].set_yticks(range(len(mode_names)))
    axes[0].set_yticklabels(mode_names, fontsize=9)
    axes[0].set_xlabel("Burst duration")
    axes[0].set_title("E9: Tipped fraction (5 seeds)")
    for i in range(len(mode_names)):
        for j in range(len(DURATIONS)):
            val = grid[i, j]
            axes[0].text(j, i, f"{int(round(val * 5))}/5", ha="center", va="center",
                         color="white" if val >= 0.6 else "black", fontsize=9)
    fig.colorbar(im, ax=axes[0], fraction=0.046)

    if rescue_rows:
        labels = [r[0] for r in RESCUE_POLICIES]
        rescued_frac = []
        post_gp = []
        for lbl in labels:
            sub = [r for r in rescue_rows if r["rescue_policy"] == lbl]
            rescued_frac.append(sum(1 for r in sub if r["rescued"]) / len(sub))
            post_gp.append(float(np.mean([r["post_rescue_goodput"] for r in sub])))
        x = np.arange(len(labels))
        axes[1].bar(x - 0.18, rescued_frac, width=0.36, label="Rescued (>=90%)", color="#0C1B48")
        axes[1].bar(x + 0.18, post_gp, width=0.36, label="Post-rescue goodput", color="#62A7EA")
        axes[1].set_xticks(x)
        axes[1].set_xticklabels(labels, rotation=25, ha="right", fontsize=8)
        axes[1].set_ylim(0, 1.1)
        axes[1].set_title("E9 Rescue (across tipped runs)")
        axes[1].legend(fontsize=8)
    fig.tight_layout()
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PNG, dpi=150)
    plt.close(fig)


def main() -> None:
    main_tasks = [(m_name, m_kw, d, s) for m_name, m_kw in MODES for d in DURATIONS for s in SEEDS]
    with multiprocessing.Pool() as pool:
        main_rows = pool.starmap(_run_main_one, main_tasks)

    OUT_MAIN.parent.mkdir(parents=True, exist_ok=True)
    with OUT_MAIN.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(main_rows[0].keys()))
        writer.writeheader()
        writer.writerows(main_rows)

    mode_map = dict(MODES)
    tipped_runs = [r for r in main_rows if r["tipped"]]
    rescue_tasks = [
        (r["mode"], mode_map[r["mode"]], r["burst_duration_s"], r["seed"], lbl, pol, cap)
        for r in tipped_runs
        for lbl, pol, cap in RESCUE_POLICIES
    ]
    rescue_rows: list[dict[str, Any]] = []
    if rescue_tasks:
        with multiprocessing.Pool() as pool:
            rescue_rows = pool.starmap(_run_rescue_one, rescue_tasks)
        with OUT_RESCUE.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rescue_rows[0].keys()))
            writer.writeheader()
            writer.writerows(rescue_rows)

    _plot(main_rows, rescue_rows)

    drain_tasks = [(cap, s) for cap in (0.25, 0.50) for s in SEEDS]
    with multiprocessing.Pool() as pool:
        drain_rows = pool.starmap(_run_drain_release_one, drain_tasks)
    out_drain = Path("results/e9_drain_release.csv")
    with out_drain.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(drain_rows[0].keys()))
        writer.writeheader()
        writer.writerows(drain_rows)

    print(f"Main runs: {len(main_rows)}, Tipped: {len(tipped_runs)}, Rescue runs: {len(rescue_rows)}, Drain-release: {len(drain_rows)}")


if __name__ == "__main__":
    main()

"""Run E7d: E7b direct vs retry_budget gateway again, with the httpx2 gateway client."""

import asyncio
from pathlib import Path

import numpy as np

from experiments.run_e7 import SEEDS, _run_direct, _run_with_gateway
from tippingpoint.config import Config
from tippingpoint.metrics import save_result

OUT_DIR = Path("results/real")


def main() -> None:
    """Run every case one at a time, so runs don't distort each other's latency."""
    for load, burst_enabled in (("noburst", False), ("burst", True)):
        summary: dict[str, dict[str, list[float]]] = {}
        for seed in SEEDS:
            cfg = Config(
                policy="sdk_default",
                seed=seed,
                failed_costs_quota=True,
                burst_enabled=burst_enabled,
                burst_capacity_fraction=0.2,
                burst_duration_s=10.0,
                total_duration_s=430.0,
            )
            for side in ("direct", "budget"):
                res = (
                    _run_direct(cfg)
                    if side == "direct"
                    else asyncio.run(_run_with_gateway(cfg, "retry_budget"))
                )
                save_result(res, OUT_DIR / f"e7d_{load}_{side}_s{seed}.json")
                s = res["summary"]
                # Same window as E7b: everything after warmup.
                done = res["series"]["tasks_completed"][int(cfg.warmup_s) :]
                row = {
                    "goodput": sum(done) / len(done),
                    "p95_s": s["p95_task_latency_s"],
                    "stuck": int(s["metastable"]),
                    "final_ratio": s["final_goodput_ratio"],
                }
                print(load, side, seed, row, "recovery", s["recovery_time_s"], flush=True)
                for key, value in row.items():
                    summary.setdefault(side, {}).setdefault(key, []).append(value)
        for side, rows in summary.items():
            print(
                f"SUMMARY {load} {side}: goodput={np.mean(rows['goodput']):.4f} "
                f"p95={np.mean(rows['p95_s']):.4f} stuck={sum(rows['stuck'])}/{len(SEEDS)} "
                f"med_final_ratio={np.median(rows['final_ratio']):.4f}",
                flush=True,
            )


if __name__ == "__main__":
    main()

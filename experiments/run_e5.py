"""Run E5: 4 configs x 3 seeds sequentially over real HTTP using the OpenAI SDK."""

import asyncio
from pathlib import Path
from typing import Any

import numpy as np

from realhttp.run import run_real_http
from tippingpoint.config import Config
from tippingpoint.metrics import save_result

CONFIGS: list[tuple[str, str, dict[str, Any]]] = [
    ("c1_sdk_fcq", "sdk_default", dict(failed_costs_quota=True)),
    ("c2_sdk_off", "sdk_default", dict(failed_costs_quota=False)),
    ("c3_budget_fcq", "retry_budget", dict(failed_costs_quota=True)),
    ("c4_noretry_fcq", "no_retry", dict(failed_costs_quota=True)),
]
SEEDS = [1, 2, 3]


def main() -> None:
    out_dir = Path("results/real")
    out_dir.mkdir(parents=True, exist_ok=True)
    for label, policy, toggles in CONFIGS:
        stuck = 0
        recs: list[float] = []
        for seed in SEEDS:
            cfg = Config(
                policy=policy,
                seed=seed,
                burst_enabled=True,
                burst_capacity_fraction=0.2,
                burst_duration_s=10.0,
                warmup_s=60.0,
                baseline_window_s=60.0,
                total_duration_s=430.0,
                **toggles,
            )
            res = asyncio.run(run_real_http(cfg))
            out_path = out_dir / f"{label}_s{seed}.json"
            save_result(res, out_path)
            s = res["summary"]
            stuck += int(s["metastable"])
            if not s["metastable"] and s["recovery_time_s"] is not None:
                recs.append(float(s["recovery_time_s"]))
            print(
                f"{label} seed={seed}: metastable={s['metastable']} "
                f"rec={s['recovery_time_s']} baseline={s['baseline_goodput']:.2f} "
                f"final_ratio={s['final_goodput_ratio']:.4f}",
                flush=True,
            )
        med_rec = float(np.median(recs)) if recs else None
        print(f"SUMMARY {label}: stuck={stuck}/{len(SEEDS)} med_rec={med_rec}", flush=True)


if __name__ == "__main__":
    main()

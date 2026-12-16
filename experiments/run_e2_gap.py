"""Run E2b sensitivity sweeps for bucket_capacity_s=10 and retry_after_jitter_s=2."""

from pathlib import Path
import shutil
from typing import Any

from experiments.run_e2b import MAX_RETRIES, SEEDS, UTILIZATIONS
from tippingpoint.fluid import predict_stuck
from tippingpoint.sweep import run_sweep

VARIANTS: list[tuple[str, dict[str, Any]]] = [
    ("bucket10", dict(bucket_capacity_s=10.0)),
    ("jitter2", dict(retry_after_jitter_s=2.0)),
]


def main() -> None:
    grid = {
        "baseline_utilization": UTILIZATIONS,
        "max_retries": MAX_RETRIES,
        "seed": SEEDS,
    }
    for name, extra in VARIANTS:
        sweep_dir = Path(f"results/E2b_{name}")
        rows = run_sweep(
            grid,
            out_dir=sweep_dir,
            overrides={"policy": "sdk_default", "failed_costs_quota": True, **extra},
        )
        shutil.copyfile(sweep_dir / "summary.csv", Path(f"results/E2b_{name}.csv"))

        fluid_match = fluid_fp = fluid_fn = 0
        print(f"\n=== E2b_{name} ===")
        print("u \\ r | " + " | ".join(str(r) for r in MAX_RETRIES))
        print("--- | " + " | ".join(["---"] * len(MAX_RETRIES)))
        for u in UTILIZATIONS:
            cells = []
            for r in MAX_RETRIES:
                cell = [
                    x
                    for x in rows
                    if x["baseline_utilization"] == u and x["max_retries"] == r
                ]
                frac = sum(1 for x in cell if x["metastable"]) / len(cell)
                cells.append(f"{frac:.2f}")
                obs = frac >= 0.5
                pred = predict_stuck(u, r)
                if pred == obs:
                    fluid_match += 1
                elif pred and not obs:
                    fluid_fp += 1
                else:
                    fluid_fn += 1
            print(f"{u:.1f} | " + " | ".join(cells))
        print(
            f"Fluid match: {fluid_match}/40 (FP={fluid_fp}, FN={fluid_fn})"
        )


if __name__ == "__main__":
    main()

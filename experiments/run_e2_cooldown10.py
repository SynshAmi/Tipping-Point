"""Rerun E2_cooldown with seeds 1..10 and update CSV/PNG."""

from pathlib import Path
import shutil

from experiments.run_e2 import DURATIONS, FRACTIONS, _plot_heatmap
from tippingpoint.sweep import run_sweep

SEEDS = list(range(1, 11))


def main() -> None:
    grid = {
        "burst_capacity_fraction": FRACTIONS,
        "burst_duration_s": DURATIONS,
        "seed": SEEDS,
    }
    sweep_dir = Path("results/E2_cooldown")
    rows = run_sweep(
        grid,
        out_dir=sweep_dir,
        overrides={"policy": "sdk_default", "key_cooldown": True},
    )
    shutil.copyfile(sweep_dir / "summary.csv", Path("results/E2_cooldown.csv"))
    stuck_grid = _plot_heatmap("cooldown", rows, Path("results/E2_cooldown.png"))

    header = ["frac \\ dur"] + [f"{int(d)}s" for d in DURATIONS]
    print(" | ".join(header))
    print(" | ".join(["---"] * len(header)))
    for i, frac in enumerate(FRACTIONS):
        vals = [f"{stuck_grid[i][j]:.2f}" for j in range(len(DURATIONS))]
        print(" | ".join([f"{frac:.1f}"] + vals))


if __name__ == "__main__":
    main()
